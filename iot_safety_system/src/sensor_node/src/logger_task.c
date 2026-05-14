#include "logger_task.h"
#include "shared_types.h"
#include "uart_protocol.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/semphr.h"
#include "esp_task_wdt.h"
#include <string.h>

/* ------------------------------------------------------------------ */
/* Extern — khai báo trong main.c                                      */
/* ------------------------------------------------------------------ */
extern SemaphoreHandle_t xSensorMutex;
extern SemaphoreHandle_t xUartTxMutex;
extern SensorState_t     gSensorState;

/* ------------------------------------------------------------------ */

void LoggerTask_Init(void)
{
    /* Đăng ký LoggerTask với Task Watchdog Timer.
     * Nếu task không gọi esp_task_wdt_reset() trong 5s → chip reset.
     * WDT đã cấu hình timeout=5s trong app_main() qua sdkconfig.defaults. */
    esp_task_wdt_add(NULL);  /* NULL = task hiện tại */
}

/* ------------------------------------------------------------------ */

void LoggerTask_Run(void *pvParam)
{
    (void)pvParam;
    LoggerTask_Init();

    SensorState_t snap;
    char frame[UART_FRAME_MAX_LEN];

    for (;;) {
        vTaskDelay(pdMS_TO_TICKS(LOGGER_PERIOD_MS));

        if (xSemaphoreTake(xSensorMutex, pdMS_TO_TICKS(100)) == pdTRUE) {
            snap = gSensorState;
            xSemaphoreGive(xSensorMutex);
        } else {
            esp_task_wdt_reset();  /* Kick WDT dù không lấy được mutex */
            continue;
        }

        uart_build_data_frame(frame, sizeof(frame), &snap);

        if (xSemaphoreTake(xUartTxMutex, pdMS_TO_TICKS(200)) == pdTRUE) {
            uart_poll_transmit(frame, (uint16_t)strlen(frame));
            xSemaphoreGive(xUartTxMutex);
        }

        /* Kick Task Watchdog — nếu LoggerTask bị treo > 5s → WDT reset chip */
        esp_task_wdt_reset();
    }
}
