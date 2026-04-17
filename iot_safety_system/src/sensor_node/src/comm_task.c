#include "comm_task.h"
#include "shared_types.h"
#include "uart_protocol.h"
#include "stm32f4xx_hal.h"
#include "FreeRTOS.h"
#include "task.h"
#include "semphr.h"
#include <string.h>
#include <stdlib.h>

/* ------------------------------------------------------------------ */
/* Extern — khai báo trong main.c                                      */
/* ------------------------------------------------------------------ */
extern UART_HandleTypeDef huart2;
extern SemaphoreHandle_t  xConfigMutex;
extern SemaphoreHandle_t  xUartTxMutex;
extern SystemConfig_t     gSystemConfig;
extern SensorState_t      gSensorState;
extern SemaphoreHandle_t  xSensorMutex;

/* Handle của CommTask — cần cho vTaskNotifyGiveFromISR */
TaskHandle_t xCommTaskHandle = NULL;

/* ------------------------------------------------------------------ */
/* Ring buffer — dùng chung với ISR (volatile)                        */
/* ------------------------------------------------------------------ */
static volatile uint8_t  s_ring_buf[COMM_RING_BUF_SIZE];
static volatile uint16_t s_head = 0;   /* ISR ghi */
static volatile uint16_t s_tail = 0;   /* Task đọc */

/* 1 byte nhận từ UART, được re-arm trong callback */
static volatile uint8_t s_rx_byte;

/* ------------------------------------------------------------------ */
/* Gọi từ HAL_UART_RxCpltCallback                                     */
/* ------------------------------------------------------------------ */
void CommTask_ISR_PushByte(uint8_t byte,
                           BaseType_t *pxHigherPriorityTaskWoken)
{
    uint16_t next_head = (s_head + 1) % COMM_RING_BUF_SIZE;
    if (next_head != s_tail) {          /* Buffer chưa đầy */
        s_ring_buf[s_head] = byte;
        s_head = next_head;
    }
    /* Flush buffer nếu quá giới hạn mà không thấy '\n' */
    uint16_t used = (s_head >= s_tail) ? (s_head - s_tail)
                                       : (COMM_RING_BUF_SIZE - s_tail + s_head);
    if (used >= COMM_RING_BUF_SIZE - 1) {
        s_head = 0;
        s_tail = 0;
    }

    if (byte == '\n' && xCommTaskHandle != NULL) {
        vTaskNotifyGiveFromISR(xCommTaskHandle, pxHigherPriorityTaskWoken);
    }
}

/* ------------------------------------------------------------------ */
/* Internal: copy frame từ ring buffer vào char array                  */
/* ------------------------------------------------------------------ */
static uint16_t ring_pop_frame(char *dst, uint16_t max_len)
{
    uint16_t i = 0;
    while (s_tail != s_head && i < max_len - 1) {
        dst[i] = (char)s_ring_buf[s_tail];
        s_tail  = (s_tail + 1) % COMM_RING_BUF_SIZE;
        if (dst[i] == '\n') { i++; break; }
        i++;
    }
    dst[i] = '\0';
    return i;
}

/* ------------------------------------------------------------------ */
/* Internal: gửi ACK frame qua UART                                   */
/* ------------------------------------------------------------------ */
static void send_ack(const char *action, const char *value)
{
    char frame[UART_FRAME_MAX_LEN];
    uart_build_ack_frame(frame, sizeof(frame), action, value);

    if (xSemaphoreTake(xUartTxMutex, pdMS_TO_TICKS(200)) == pdTRUE) {
        uart_poll_transmit(frame, (uint16_t)strlen(frame));
        xSemaphoreGive(xUartTxMutex);
    }
}

/* ------------------------------------------------------------------ */

void CommTask_Init(void)
{
    /* Khởi động UART RX interrupt — nhận từng byte */
    HAL_UART_Receive_IT(&huart2, (uint8_t *)&s_rx_byte, 1);
}

/* ------------------------------------------------------------------ */

void CommTask_Run(void *pvParam)
{
    (void)pvParam;
    xCommTaskHandle = xTaskGetCurrentTaskHandle();
    CommTask_Init();

    char frame[UART_FRAME_MAX_LEN];
    char action[12], value[12];

    for (;;) {
        /* Block cho đến khi ISR notify (khi nhận được '\n') */
        ulTaskNotifyTake(pdTRUE, portMAX_DELAY);

        ring_pop_frame(frame, sizeof(frame));

        /* --- DEBUG LOG --- */
        char dbg[128];
        snprintf(dbg, sizeof(dbg), "DEBUG: RX Frame=[%s]\n", frame);
        if (xSemaphoreTake(xUartTxMutex, pdMS_TO_TICKS(100)) == pdTRUE) {
            uart_poll_transmit(dbg, (uint16_t)strlen(dbg));
            xSemaphoreGive(xUartTxMutex);
        }

        /* Parse và kiểm tra checksum */
        if (!uart_parse_cmd_frame(frame, action, value)) {
            snprintf(dbg, sizeof(dbg), "DEBUG: Parse Failed (Checksum mismatch or Invalid Format)\n");
            if (xSemaphoreTake(xUartTxMutex, pdMS_TO_TICKS(100)) == pdTRUE) {
                uart_poll_transmit(dbg, (uint16_t)strlen(dbg));
                xSemaphoreGive(xUartTxMutex);
            }
            continue;   /* Drop frame lỗi, không thay đổi config */
        }
        
        snprintf(dbg, sizeof(dbg), "DEBUG: Parse OK: CMD=%s, VAL=%s\n", action, value);
        if (xSemaphoreTake(xUartTxMutex, pdMS_TO_TICKS(100)) == pdTRUE) {
            uart_poll_transmit(dbg, (uint16_t)strlen(dbg));
            xSemaphoreGive(xUartTxMutex);
        }

        /* Xử lý từng ACTION */
        if (strncmp(action, "SET_TEMP", 8) == 0) {
            float setpoint = strtof(value, NULL);
            if (setpoint >= 10.0f && setpoint <= 60.0f) {
                if (xSemaphoreTake(xConfigMutex, pdMS_TO_TICKS(50)) == pdTRUE) {
                    gSystemConfig.temp_setpoint = setpoint;
                    xSemaphoreGive(xConfigMutex);
                }
            }
        }
        else if (strncmp(action, "SET_FAN", 7) == 0) {
            uint8_t duty = (uint8_t)strtoul(value, NULL, 10);
            if (duty <= 100) {
                if (xSemaphoreTake(xSensorMutex, pdMS_TO_TICKS(50)) == pdTRUE) {
                    gSensorState.fan_duty = duty;
                    xSemaphoreGive(xSensorMutex);
                }
            }
        }
        else if (strncmp(action, "SET_LED", 7) == 0) {
            uint8_t state = (uint8_t)strtoul(value, NULL, 10);
            if (state <= 1) {
                if (xSemaphoreTake(xSensorMutex, pdMS_TO_TICKS(50)) == pdTRUE) {
                    gSensorState.led_status = state;
                    xSemaphoreGive(xSensorMutex);
                }
                /* Kích Relay PD0 trực tiếp */
                HAL_GPIO_WritePin(GPIOD, GPIO_PIN_0,
                                  state ? GPIO_PIN_SET : GPIO_PIN_RESET);
            }
        }
        else if (strncmp(action, "PING", 4) == 0) {
            /* Không cần làm gì, chỉ ACK */
        }
        /* else: unknown action — drop, chỉ gửi ACK để Pi biết đã nhận */

        /* Gửi ACK trong vòng 500ms */
        send_ack(action, value);
    }
}

/* ------------------------------------------------------------------ */
/* HAL UART RX Interrupt Callback — re-arm sau mỗi byte               */
/* ------------------------------------------------------------------ */
void HAL_UART_RxCpltCallback(UART_HandleTypeDef *huart)
{
    if (huart->Instance == USART2) {
        BaseType_t xHigherPriorityTaskWoken = pdFALSE;
        CommTask_ISR_PushByte(s_rx_byte, &xHigherPriorityTaskWoken);
        HAL_UART_Receive_IT(&huart2, (uint8_t *)&s_rx_byte, 1);
        portYIELD_FROM_ISR(xHigherPriorityTaskWoken);
    }
}
