#include "pid_task.h"
#include "shared_types.h"
#include "stm32f4xx_hal.h"
#include "FreeRTOS.h"
#include "task.h"
#include "semphr.h"

/* ------------------------------------------------------------------ */
/* Extern — khai báo trong main.c                                      */
/* ------------------------------------------------------------------ */
extern TIM_HandleTypeDef  htim3;
extern SemaphoreHandle_t  xSensorMutex;
extern SemaphoreHandle_t  xConfigMutex;
extern SensorState_t      gSensorState;
extern SystemConfig_t     gSystemConfig;

/* ------------------------------------------------------------------ */
/* Internal: clamp float về [min, max]                                */
/* ------------------------------------------------------------------ */
static float clampf(float v, float lo, float hi)
{
    if (v < lo) return lo;
    if (v > hi) return hi;
    return v;
}

/* ------------------------------------------------------------------ */
/* Internal: áp duty cycle lên TIM3 CH1                               */
/* ------------------------------------------------------------------ */
static void set_fan_pwm(uint8_t duty)
{
    uint32_t ccr = ((uint32_t)duty * (PWM_MAX_CCR + 1)) / 100U;
    __HAL_TIM_SET_COMPARE(&htim3, TIM_CHANNEL_1, ccr);
}

/* ------------------------------------------------------------------ */

void PIDTask_Init(void)
{
    HAL_TIM_PWM_Start(&htim3, TIM_CHANNEL_1);
    set_fan_pwm(0);
}

/* ------------------------------------------------------------------ */

void PIDTask_Run(void *pvParam)
{
    (void)pvParam;
    PIDTask_Init();

    /* Trạng thái PID — tĩnh, không cấp phát động */
    float integral  = 0.0f;
    float prev_err  = 0.0f;

    /* Cached values — dùng khi không lấy được Mutex */
    float cached_temp     = TEMP_SETPOINT_DEFAULT;
    float cached_setpoint = TEMP_SETPOINT_DEFAULT;

    TickType_t xLastWakeTime = xTaskGetTickCount();

    for (;;) {
        vTaskDelayUntil(&xLastWakeTime, pdMS_TO_TICKS(PID_PERIOD_MS));

        /* Đọc nhiệt độ với timeout 50ms — không portMAX_DELAY */
        if (xSemaphoreTake(xSensorMutex, pdMS_TO_TICKS(50)) == pdTRUE) {
            cached_temp = gSensorState.temperature;
            xSemaphoreGive(xSensorMutex);
        }
        /* else: dùng cached_temp từ lần trước */

        /* Đọc setpoint với timeout 50ms */
        if (xSemaphoreTake(xConfigMutex, pdMS_TO_TICKS(50)) == pdTRUE) {
            cached_setpoint = gSystemConfig.temp_setpoint;
            xSemaphoreGive(xConfigMutex);
        }

        /* ---------------------------------------------------------------- */
        /* Tính PID                                                          */
        /* ---------------------------------------------------------------- */
        float error    = cached_setpoint - cached_temp;
        float deriv    = (error - prev_err) / PID_DT;

        integral += error * PID_DT;  /* Tích lũy trước */

        float output_raw = PID_KP * error
                         + PID_KI * integral
                         + PID_KD * deriv;

        /* Anti-windup: clamp output và rollback integral nếu bão hòa */
        float output;
        if (output_raw > 100.0f) {
            output    = 100.0f;
            integral -= error * PID_DT;  /* Rollback */
        } else if (output_raw < 0.0f) {
            output    = 0.0f;
            integral -= error * PID_DT;  /* Rollback */
        } else {
            output = output_raw;
        }

        prev_err = error;

        /* Cập nhật PWM */
        uint8_t duty = (uint8_t)clampf(output, 0.0f, 100.0f);
        set_fan_pwm(duty);

        /* Ghi lại fan_duty vào SensorState để LoggerTask gửi lên Pi */
        if (xSemaphoreTake(xSensorMutex, pdMS_TO_TICKS(20)) == pdTRUE) {
            gSensorState.fan_duty = duty;
            xSemaphoreGive(xSensorMutex);
        }
    }
}
