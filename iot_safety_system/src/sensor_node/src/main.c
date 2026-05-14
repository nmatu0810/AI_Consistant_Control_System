#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/semphr.h"
#include "driver/gpio.h"
#include "driver/ledc.h"
#include "esp_task_wdt.h"

#include "shared_types.h"
#include "sensor_task.h"
#include "comm_task.h"
#include "pid_task.h"
#include "logger_task.h"

/* ================================================================== */
/* ESP32 GPIO Pin Definitions                                          */
/* ================================================================== */
#define PIN_RELAY       GPIO_NUM_23   /* Relay đèn chính — GPIO23 không có boot pull-up */
#define PIN_DHT22       GPIO_NUM_4    /* DHT22 data — INPUT+PULLUP trước scheduler */
#define PIN_BUZZER      GPIO_NUM_19   /* Còi báo active buzzer — output qua transistor NPN */
#define PIN_MIST_LED    GPIO_NUM_5    /* LED xanh giả lập phun sương — output trực tiếp */

/* ================================================================== */
/* Shared Global State — bảo vệ bởi Mutex tương ứng                   */
/* ================================================================== */
SensorState_t  gSensorState  = {
    .temperature = 0, .fan_duty = 0, .led_status = 0,
    .buzzer_status = 0, .mist_led_status = 0
};
SystemConfig_t gSystemConfig = { .temp_setpoint = TEMP_SETPOINT_DEFAULT, .mode = 0 };

/* ================================================================== */
/* FreeRTOS Mutex Handles                                              */
/* ================================================================== */
SemaphoreHandle_t xSensorMutex;
SemaphoreHandle_t xConfigMutex;
SemaphoreHandle_t xUartTxMutex;

/* ================================================================== */
/* app_main — ESP-IDF entry point (chạy trong FreeRTOS task)          */
/* ================================================================== */
void app_main(void)
{
    /* --- GPIO: Relay output — mặc định OFF (an toàn) --- */
    gpio_config_t relay_conf = {
        .pin_bit_mask  = (1ULL << PIN_RELAY),
        .mode          = GPIO_MODE_OUTPUT_OD, /* Open-Drain để tương thích relay 5V */
        .pull_up_en    = GPIO_PULLUP_DISABLE,
        .pull_down_en  = GPIO_PULLDOWN_DISABLE,
        .intr_type     = GPIO_INTR_DISABLE,
    };
    gpio_config(&relay_conf);
    /* Module relay Active HIGH → set LOW để relay TẮT an toàn khi khởi động */
    gpio_set_level(PIN_RELAY, 0);

    /* --- GPIO: Buzzer (GPIO19) — OUTPUT, default OFF --- */
    gpio_config_t buzzer_conf = {
        .pin_bit_mask  = (1ULL << PIN_BUZZER),
        .mode          = GPIO_MODE_OUTPUT,
        .pull_up_en    = GPIO_PULLUP_DISABLE,
        .pull_down_en  = GPIO_PULLDOWN_DISABLE,
        .intr_type     = GPIO_INTR_DISABLE,
    };
    gpio_config(&buzzer_conf);
    gpio_set_level(PIN_BUZZER, 0);

    /* --- GPIO: Mist LED xanh (GPIO5) — OUTPUT, default OFF --- */
    gpio_config_t mist_conf = {
        .pin_bit_mask  = (1ULL << PIN_MIST_LED),
        .mode          = GPIO_MODE_OUTPUT,
        .pull_up_en    = GPIO_PULLUP_DISABLE,
        .pull_down_en  = GPIO_PULLDOWN_DISABLE,
        .intr_type     = GPIO_INTR_DISABLE,
    };
    gpio_config(&mist_conf);
    gpio_set_level(PIN_MIST_LED, 0);

    /* --- GPIO: DHT22 — INPUT+PULLUP trước khi SensorTask khởi động.
     * DHT22 spec: DATA phải HIGH ≥1s trước lần đọc đầu.             */
    gpio_config_t dht_conf = {
        .pin_bit_mask  = (1ULL << PIN_DHT22),
        .mode          = GPIO_MODE_INPUT,
        .pull_up_en    = GPIO_PULLUP_ENABLE,
        .pull_down_en  = GPIO_PULLDOWN_DISABLE,
        .intr_type     = GPIO_INTR_DISABLE,
    };
    gpio_config(&dht_conf);

    /* --- Task Watchdog: 5s timeout, panic khi hết hạn --- */
    esp_task_wdt_config_t twdt_cfg = {
        .timeout_ms     = 5000,
        .idle_core_mask = 0,
        .trigger_panic  = true,
    };
    esp_task_wdt_reconfigure(&twdt_cfg);

    /* --- Mutexes --- */
    xSensorMutex  = xSemaphoreCreateMutex();
    xConfigMutex  = xSemaphoreCreateMutex();
    xUartTxMutex  = xSemaphoreCreateMutex();

    /* --- Tạo 5 Task (dynamic allocation — ESP32 có 520KB SRAM) ---
     * Stack size tính bằng bytes. 4096 bytes = đủ cho ESP32 task overhead.
     * SensorTask dùng 8192 vì bit-bang DHT22 + I2C HAL stack sâu hơn.  */
    xTaskCreate(SensorTask_Run,  "Sensor",  8192, NULL, SENSOR_TASK_PRIORITY,  NULL);
    xTaskCreate(CommTask_Run,    "Comm",    4096, NULL, COMM_TASK_PRIORITY,    NULL);
    xTaskCreate(PIDTask_Run,     "PID",     4096, NULL, PID_TASK_PRIORITY,     NULL);
    xTaskCreate(LoggerTask_Run,  "Logger",  4096, NULL, LOGGER_TASK_PRIORITY,  NULL);

    /* app_main trả về → task bị xóa, scheduler tiếp tục chạy 4 task trên */
}

/* ================================================================== */
/* Stack Overflow Hook — dừng an toàn, reset chip                     */
/* ================================================================== */
void vApplicationStackOverflowHook(TaskHandle_t xTask, char *pcTaskName)
{
    (void)xTask; (void)pcTaskName;
    gpio_set_level(PIN_RELAY, 0);   /* Active HIGH relay → LOW = TẮT an toàn */
    gpio_set_level(PIN_BUZZER, 0);  /* Tắt buzzer */
    gpio_set_level(PIN_MIST_LED, 0);/* Tắt LED phun sương */
    /* LEDC duty = 0 để dừng quạt */
    ledc_set_duty(LEDC_LOW_SPEED_MODE, LEDC_CHANNEL_0, 0);
    ledc_update_duty(LEDC_LOW_SPEED_MODE, LEDC_CHANNEL_0);
    esp_restart();
}
