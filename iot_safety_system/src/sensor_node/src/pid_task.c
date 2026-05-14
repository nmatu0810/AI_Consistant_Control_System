#include "pid_task.h"
#include "shared_types.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/semphr.h"
#include "driver/ledc.h"

/* ------------------------------------------------------------------ */
/* ESP32 LEDC (PWM) Configuration                                      */
/* Thay tháº¿ TIM3 CH1 cá»§a ESP32 báº±ng LEDC cá»§a ESP-IDF                  */
/* ------------------------------------------------------------------ */
#define FAN_LEDC_MODE      LEDC_LOW_SPEED_MODE
#define FAN_LEDC_CHANNEL   LEDC_CHANNEL_0
#define FAN_LEDC_TIMER     LEDC_TIMER_0
#define FAN_LEDC_RES       LEDC_TIMER_10_BIT   /* 10-bit = 0..1023 */
#define FAN_LEDC_FREQ_HZ   25000               /* 25kHz cho quáº¡t */
#define FAN_GPIO           GPIO_NUM_18          /* LEDC output pin */

/* ------------------------------------------------------------------ */
/* Extern â€” khai bÃ¡o trong main.c                                      */
/* ------------------------------------------------------------------ */
extern SemaphoreHandle_t xSensorMutex;
extern SemaphoreHandle_t xConfigMutex;
extern SensorState_t     gSensorState;
extern SystemConfig_t    gSystemConfig;

/* ------------------------------------------------------------------ */
/* Internal: clamp float vá» [min, max]                                */
/* ------------------------------------------------------------------ */
static float clampf(float v, float lo, float hi)
{
    if (v < lo) return lo;
    if (v > hi) return hi;
    return v;
}

/* ------------------------------------------------------------------ */
/* Internal: Ã¡p duty cycle lÃªn LEDC CH0                               */
/* duty: 0-100 (%) â†’ mapped sang 0-1023 (10-bit)                     */
/* ------------------------------------------------------------------ */
static void set_fan_pwm(uint8_t duty)
{
    uint32_t duty_val = ((uint32_t)duty * (PWM_MAX_DUTY + 1)) / 100U;
    ledc_set_duty(FAN_LEDC_MODE, FAN_LEDC_CHANNEL, duty_val);
    ledc_update_duty(FAN_LEDC_MODE, FAN_LEDC_CHANNEL);
}

/* ------------------------------------------------------------------ */

void PIDTask_Init(void)
{
    /* Cáº¥u hÃ¬nh LEDC Timer 0 â€” 25kHz, 10-bit */
    ledc_timer_config_t ledc_timer = {
        .duty_resolution = FAN_LEDC_RES,
        .freq_hz         = FAN_LEDC_FREQ_HZ,
        .speed_mode      = FAN_LEDC_MODE,
        .timer_num       = FAN_LEDC_TIMER,
        .clk_cfg         = LEDC_AUTO_CLK,
    };
    ledc_timer_config(&ledc_timer);

    /* Cáº¥u hÃ¬nh LEDC Channel 0 â€” GPIO18 */
    ledc_channel_config_t ledc_ch = {
        .channel    = FAN_LEDC_CHANNEL,
        .duty       = 0,
        .gpio_num   = FAN_GPIO,
        .speed_mode = FAN_LEDC_MODE,
        .hpoint     = 0,
        .timer_sel  = FAN_LEDC_TIMER,
    };
    ledc_channel_config(&ledc_ch);

    set_fan_pwm(0);  /* Khá»Ÿi Ä‘á»™ng vá»›i quáº¡t táº¯t */
}

/* ------------------------------------------------------------------ */

void PIDTask_Run(void *pvParam)
{
    (void)pvParam;
    PIDTask_Init();

    float integral  = 0.0f;
    float prev_err  = 0.0f;

    float   cached_temp     = TEMP_SETPOINT_DEFAULT;
    float   cached_setpoint = TEMP_SETPOINT_DEFAULT;
    uint8_t cached_mode     = 0;  /* 0=AUTO, 1=MANUAL */

    TickType_t xLastWakeTime = xTaskGetTickCount();

    for (;;) {
        vTaskDelayUntil(&xLastWakeTime, pdMS_TO_TICKS(PID_PERIOD_MS));

        if (xSemaphoreTake(xSensorMutex, pdMS_TO_TICKS(50)) == pdTRUE) {
            cached_temp = gSensorState.temperature;
            xSemaphoreGive(xSensorMutex);
        }

        if (xSemaphoreTake(xConfigMutex, pdMS_TO_TICKS(50)) == pdTRUE) {
            cached_setpoint = gSystemConfig.temp_setpoint;
            cached_mode     = gSystemConfig.mode;
            xSemaphoreGive(xConfigMutex);
        }

        uint8_t duty;

        if (cached_mode == 1) {
            /* ------------------------------------------------------------ */
            /* MANUAL: giá»¯ nguyÃªn fan_duty do CommTask ghi â€” khÃ´ng tÃ­nh PID */
            /* ------------------------------------------------------------ */
            if (xSemaphoreTake(xSensorMutex, pdMS_TO_TICKS(20)) == pdTRUE) {
                duty = gSensorState.fan_duty;
                xSemaphoreGive(xSensorMutex);
            } else {
                duty = 0;
            }
            /* Reset integral Ä‘á»ƒ PID khÃ´ng windup khi quay láº¡i AUTO */
            integral = 0.0f;
            prev_err = 0.0f;
        } else {
            /* ------------------------------------------------------------ */
            /* AUTO: tÃ­nh PID â€” Cooling: error dÆ°Æ¡ng khi nÃ³ng â†’ quáº¡t cháº¡y  */
            /* ------------------------------------------------------------ */
            float error = cached_temp - cached_setpoint;
            float deriv = (error - prev_err) / PID_DT;

            integral += error * PID_DT;

            float output_raw = PID_KP * error
                             + PID_KI * integral
                             + PID_KD * deriv;

            /* Anti-windup */
            float output;
            if (output_raw > 100.0f) {
                output    = 100.0f;
                integral -= error * PID_DT;
            } else if (output_raw < 0.0f) {
                output    = 0.0f;
                integral -= error * PID_DT;
            } else {
                output = output_raw;
            }

            prev_err = error;
            duty = (uint8_t)clampf(output, 0.0f, 100.0f);
        }

        set_fan_pwm(duty);

        if (xSemaphoreTake(xSensorMutex, pdMS_TO_TICKS(20)) == pdTRUE) {
            gSensorState.fan_duty = duty;
            xSemaphoreGive(xSensorMutex);
        }
    }
}
