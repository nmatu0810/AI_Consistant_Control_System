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
extern UART_HandleTypeDef  huart2;
extern IWDG_HandleTypeDef  hiwdg;
extern SemaphoreHandle_t   xSensorMutex;
extern SemaphoreHandle_t   xUartTxMutex;
extern SensorState_t       gSensorState;

/* ------------------------------------------------------------------ */
/* Static task storage                                                 */
/* ------------------------------------------------------------------ */
static StackType_t  s_stack[LOGGER_TASK_STACK_DEPTH];
static StaticTask_t s_tcb;

/* ------------------------------------------------------------------ */

void LoggerTask_Init(void) { /* Không cần khởi tạo thêm */ }

/* ------------------------------------------------------------------ */

void LoggerTask_Run(void *pvParam)
{
    (void)pvParam;

    SensorState_t snap;
    char frame[UART_FRAME_MAX_LEN];

    for (;;) {
        vTaskDelay(pdMS_TO_TICKS(LOGGER_PERIOD_MS));

        /* Bước 1: Copy SensorState ra local dưới Mutex */
        if (xSemaphoreTake(xSensorMutex, pdMS_TO_TICKS(100)) == pdTRUE) {
            snap = gSensorState;    /* Struct copy */
            xSemaphoreGive(xSensorMutex);
        } else {
            /* Không lấy được Mutex — vẫn kick IWDG, bỏ qua lần gửi này */
            HAL_IWDG_Refresh(&hiwdg);
            continue;
        }

        /* Bước 2: Build DATA frame */
        uart_build_data_frame(frame, sizeof(frame), &snap);

        /* Bước 3: Gửi qua UART dưới UartTx Mutex */
        if (xSemaphoreTake(xUartTxMutex, pdMS_TO_TICKS(200)) == pdTRUE) {
            HAL_UART_Transmit(&huart2, (uint8_t *)frame,
                              (uint16_t)strlen(frame), 200);
            xSemaphoreGive(xUartTxMutex);
        }

        /* Bước 4: Kick IWDG — đây là chỗ DUY NHẤT kick watchdog */
        HAL_IWDG_Refresh(&hiwdg);
    }
}
