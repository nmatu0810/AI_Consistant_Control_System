#include "logger_task.h"
#include "shared_types.h"
#include "uart_protocol.h"
#include "stm32f4xx_hal.h"
#include "FreeRTOS.h"
#include "task.h"
#include "semphr.h"
#include <string.h>

/* ------------------------------------------------------------------ */
/* Extern — khai báo trong main.c                                      */
/* ------------------------------------------------------------------ */
extern IWDG_HandleTypeDef  hiwdg;
extern SemaphoreHandle_t   xSensorMutex;
extern SemaphoreHandle_t   xUartTxMutex;
extern SensorState_t       gSensorState;

void LoggerTask_Init(void) { /* Không cần khởi tạo thêm */ }

/* ------------------------------------------------------------------ */

void LoggerTask_Run(void *pvParam)
{
    (void)pvParam;

    SensorState_t snap;
    char frame[UART_FRAME_MAX_LEN];

    for (;;) {
        vTaskDelay(pdMS_TO_TICKS(LOGGER_PERIOD_MS));

        if (xSemaphoreTake(xSensorMutex, pdMS_TO_TICKS(100)) == pdTRUE) {
            snap = gSensorState;
            xSemaphoreGive(xSensorMutex);
        } else {
            HAL_IWDG_Refresh(&hiwdg);
            continue;
        }

        uart_build_data_frame(frame, sizeof(frame), &snap);

        if (xSemaphoreTake(xUartTxMutex, pdMS_TO_TICKS(200)) == pdTRUE) {
            uart_poll_transmit(frame, (uint16_t)strlen(frame));
            xSemaphoreGive(xUartTxMutex);
        }

        HAL_IWDG_Refresh(&hiwdg);
    }
}
