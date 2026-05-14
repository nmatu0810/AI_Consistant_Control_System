#include "comm_task.h"
#include "shared_types.h"
#include "uart_protocol.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/semphr.h"
#include "driver/uart.h"
#include "driver/gpio.h"
#include <string.h>
#include <stdlib.h>

/* ------------------------------------------------------------------ */
/* ESP32 Pin Definitions — UART2                                       */
/* ------------------------------------------------------------------ */
#define COMM_UART_PORT   UART_NUM_2
#define COMM_UART_TX     GPIO_NUM_17   /* ESP32 UART2 TX → Raspberry Pi RX */
#define COMM_UART_RX     GPIO_NUM_16   /* ESP32 UART2 RX ← Raspberry Pi TX */
#define COMM_UART_BAUD   115200
#define GPIO_RELAY       GPIO_NUM_23   /* Relay đèn chính — GPIO23 */
#define GPIO_BUZZER      GPIO_NUM_19   /* Còi báo active buzzer — GPIO19 */
#define GPIO_MIST_LED    GPIO_NUM_5    /* LED xanh giả lập phun sương — GPIO5 */

/* ------------------------------------------------------------------ */
/* Extern — khai báo trong main.c                                      */
/* ------------------------------------------------------------------ */
extern SemaphoreHandle_t xConfigMutex;
extern SemaphoreHandle_t xUartTxMutex;
extern SemaphoreHandle_t xSensorMutex;
extern SystemConfig_t    gSystemConfig;
extern SensorState_t     gSensorState;

/* ------------------------------------------------------------------ */
/* CommTask_Init — cài đặt UART2 driver                               */
/* ------------------------------------------------------------------ */
void CommTask_Init(void)
{
    uart_config_t uart_cfg = {
        .baud_rate  = COMM_UART_BAUD,
        .data_bits  = UART_DATA_8_BITS,
        .parity     = UART_PARITY_DISABLE,
        .stop_bits  = UART_STOP_BITS_1,
        .flow_ctrl  = UART_HW_FLOWCTRL_DISABLE,
    };
    uart_param_config(COMM_UART_PORT, &uart_cfg);
    uart_set_pin(COMM_UART_PORT, COMM_UART_TX, COMM_UART_RX,
                 UART_PIN_NO_CHANGE, UART_PIN_NO_CHANGE);

    /* RX buffer 1024B, TX buffer 256B — ESP-IDF driver quản lý ISR nội bộ */
    uart_driver_install(COMM_UART_PORT, 1024, 256, 0, NULL, 0);

    /* GPIO_BUZZER (GPIO19) và GPIO_MIST_LED (GPIO5) đã được cấu hình từ app_main().
     * CommTask chỉ cần set level — không cần gpio_config lại. */
    gpio_set_level(GPIO_BUZZER, 0);
    gpio_set_level(GPIO_MIST_LED, 0);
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
/* Internal: xử lý frame CMD đã nhận đủ                               */
/* ------------------------------------------------------------------ */
static void process_frame(const char *frame)
{
    char action[12], value[12];

    if (!uart_parse_cmd_frame(frame, action, value)) {
        return;
    }

    /* Xử lý từng ACTION */
    if (strncmp(action, "SET_TEMP", 8) == 0) {
        float setpoint = strtof(value, NULL);
        if (setpoint >= 10.0f && setpoint <= 60.0f) {
            if (xSemaphoreTake(xConfigMutex, pdMS_TO_TICKS(50)) == pdTRUE) {
                gSystemConfig.temp_setpoint = setpoint;
                gSystemConfig.mode = 0;  /* SET_TEMP → trả về AUTO/PID */
                xSemaphoreGive(xConfigMutex);
            }
        }
    }
    else if (strncmp(action, "SET_FAN", 7) == 0) {
        uint8_t duty = (uint8_t)strtoul(value, NULL, 10);
        if (duty <= 100) {
            /* MANUAL: lưu duty + báo PIDTask không ghi đè */
            if (xSemaphoreTake(xConfigMutex, pdMS_TO_TICKS(50)) == pdTRUE) {
                gSystemConfig.mode = 1;  /* MANUAL override */
                xSemaphoreGive(xConfigMutex);
            }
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
            /* Module relay Active HIGH: HIGH = relay bật, LOW = relay tắt */
            gpio_set_level(GPIO_RELAY, state ? 1 : 0);
        }
    }
    else if (strncmp(action, "SET_BUZZER", 10) == 0) {
        uint8_t bstate = (uint8_t)strtoul(value, NULL, 10);
        if (bstate <= 1) {
            gpio_set_level(GPIO_BUZZER, bstate);
            if (xSemaphoreTake(xSensorMutex, pdMS_TO_TICKS(50)) == pdTRUE) {
                gSensorState.buzzer_status = bstate;
                xSemaphoreGive(xSensorMutex);
            }
        }
    }
    else if (strncmp(action, "SET_MIST", 8) == 0) {
        uint8_t mstate = (uint8_t)strtoul(value, NULL, 10);
        if (mstate <= 1) {
            gpio_set_level(GPIO_MIST_LED, mstate);
            if (xSemaphoreTake(xSensorMutex, pdMS_TO_TICKS(50)) == pdTRUE) {
                gSensorState.mist_led_status = mstate;
                xSemaphoreGive(xSensorMutex);
            }
        }
    }
    else if (strncmp(action, "PING", 4) == 0) {
        /* Không cần làm gì, chỉ ACK */
    }
    /* else: unknown action — chỉ gửi ACK để Pi biết đã nhận */

    /* Gửi ACK trong vòng 500ms */
    send_ack(action, value);
}

/* ------------------------------------------------------------------ */
/* CommTask_Run — đọc UART byte-by-byte, build frame, xử lý CMD       */
/* Thay thế ISR ring buffer bằng uart_read_bytes() của ESP-IDF driver */
/* ------------------------------------------------------------------ */
void CommTask_Run(void *pvParam)
{
    (void)pvParam;
    CommTask_Init();

    char    frame[UART_FRAME_MAX_LEN];
    uint16_t i = 0;
    uint8_t  byte;

    for (;;) {
        /* Block cho đến khi có byte — ESP-IDF UART driver dùng ISR nội bộ */
        int len = uart_read_bytes(COMM_UART_PORT, &byte, 1, portMAX_DELAY);
        if (len < 1) continue;

        if (i < UART_FRAME_MAX_LEN - 1) {
            frame[i++] = (char)byte;
            if (byte == '\n') {
                frame[i] = '\0';
                process_frame(frame);
                i = 0;
            }
        } else {
            /* Buffer tràn — reset, bỏ frame hiện tại */
            i = 0;
        }
    }
}
