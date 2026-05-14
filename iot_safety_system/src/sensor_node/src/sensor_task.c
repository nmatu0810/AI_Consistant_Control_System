#include "sensor_task.h"
#include "shared_types.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/semphr.h"
#include "driver/gpio.h"
#include "driver/i2c.h"
#include "driver/adc.h"
#include "esp_timer.h"
#include "rom/ets_sys.h"
#include <string.h>

/* ------------------------------------------------------------------ */
/* Extern — khai báo trong main.c                                      */
/* ------------------------------------------------------------------ */
extern SemaphoreHandle_t xSensorMutex;
extern SensorState_t     gSensorState;

/* ------------------------------------------------------------------ */
/* ESP32 Pin Definitions                                               */
/* ------------------------------------------------------------------ */
#define DHT22_GPIO       GPIO_NUM_4     /* Bit-bang — INPUT+PULLUP đã set trong app_main */
#define I2C_PORT         I2C_NUM_0
#define I2C_SCL          GPIO_NUM_22    /* CCS811 SCL */
#define I2C_SDA          GPIO_NUM_21    /* CCS811 SDA */
#define I2C_FREQ_HZ      100000
#define LDR_ADC_CHANNEL  ADC1_CHANNEL_6 /* GPIO34 */

/* ------------------------------------------------------------------ */
/* DHT22 — Bit-bang trên GPIO4                                        */
/* Dùng esp_timer_get_time() (µs) thay DWT->CYCCNT (ARM Cortex-M)    */
/* ------------------------------------------------------------------ */

static inline int wait_for_level(gpio_num_t pin, int level, uint32_t timeout_us)
{
    int64_t deadline = esp_timer_get_time() + (int64_t)timeout_us;
    while (gpio_get_level(pin) != level) {
        if (esp_timer_get_time() >= deadline) return 0;
    }
    return 1;
}

/**
 * dht22_read — đọc DHT22 trên GPIO4.
 * PHẢI gọi trong taskENTER_CRITICAL() để tránh jitter interrupt.
 * @return 0=OK, 1=NoResp_low, 2=NoResp_high, 3=NoResp_end,
 *         4=Bit_timeout, 6=Checksum_fail
 */
static int dht22_read(uint8_t *temp_int_out, uint8_t *temp_dec_out,
                      uint8_t *hum_int_out,  uint8_t *hum_dec_out)
{
    uint8_t data[5] = {0};

    /* Bước 1: MCU kéo thấp 20ms — tín hiệu khởi động DHT22 */
    gpio_set_direction(DHT22_GPIO, GPIO_MODE_OUTPUT);
    gpio_set_level(DHT22_GPIO, 0);
    ets_delay_us(20000);

    /* Bước 2: Chuyển sang INPUT+PULLUP — KHÔNG set OUTPUT_HIGH trước */
    gpio_set_direction(DHT22_GPIO, GPIO_MODE_INPUT);
    gpio_set_pull_mode(DHT22_GPIO, GPIO_PULLUP_ONLY);

    /* Chờ line lên HIGH (pull-up, ~10-40µs) */
    ets_delay_us(40);

    /* Handshake: chờ DHT22 kéo LOW (~30µs sau release) */
    if (!wait_for_level(DHT22_GPIO, 0, 200)) return 1;  /* NoResp_low  */
    /* Chờ DHT22 LOW kết thúc (~80µs) */
    if (!wait_for_level(DHT22_GPIO, 1, 200)) return 2;  /* NoResp_high */
    /* Chờ DHT22 HIGH kết thúc (~80µs) */
    if (!wait_for_level(DHT22_GPIO, 0, 200)) return 3;  /* NoResp_end  */

    /* Bước 3: Đọc 40 bit — fixed-delay 30µs approach.
     * bit "0": HIGH ~26-28µs → tại 30µs đã LOW  → đọc 0
     * bit "1": HIGH ~70µs   → tại 30µs còn HIGH → đọc 1  */
    for (int i = 0; i < 5; i++) {
        for (int j = 7; j >= 0; j--) {
            /* Chờ rising edge (kết thúc preamble LOW ~50µs) */
            if (!wait_for_level(DHT22_GPIO, 1, 200)) return 4;
            /* Sampling point: delay 30µs */
            ets_delay_us(30);
            /* Sample bit */
            if (gpio_get_level(DHT22_GPIO) == 1) {
                data[i] |= (1U << j);
            }
            /* Chờ về LOW để sync cho bit kế tiếp */
            wait_for_level(DHT22_GPIO, 0, 200);  /* best-effort */
        }
    }

    /* Bước 4: Verify checksum */
    uint8_t sum = data[0] + data[1] + data[2] + data[3];
    if (data[4] != (sum & 0xFF)) return 6;

    /* Bước 5: Decode DHT22 (16-bit cho cả hum và temp, chia 10) */
    *hum_int_out  = data[0];
    *hum_dec_out  = data[1];
    *temp_int_out = data[2] & 0x7F;  /* bit7 = dấu âm */
    *temp_dec_out = data[3];
    /* Lưu ý: temp âm khi (data[2] & 0x80) — chưa xử lý cho đơn giản */
    return 0;
}

/* ------------------------------------------------------------------ */
/* CCS811 — I2C0, địa chỉ 7-bit 0x5A                                 */
/* ------------------------------------------------------------------ */
#define CCS811_ADDR      0x5A
#define CCS811_REG_STATUS  0x00
#define CCS811_REG_MEAS    0x01
#define CCS811_REG_ALG_RES 0x02
#define CCS811_APP_START   0xF4

static esp_err_t i2c_write(uint8_t addr, const uint8_t *data, size_t len)
{
    i2c_cmd_handle_t cmd = i2c_cmd_link_create();
    i2c_master_start(cmd);
    i2c_master_write_byte(cmd, (addr << 1) | I2C_MASTER_WRITE, true);
    i2c_master_write(cmd, data, len, true);
    i2c_master_stop(cmd);
    esp_err_t ret = i2c_master_cmd_begin(I2C_PORT, cmd, pdMS_TO_TICKS(50));
    i2c_cmd_link_delete(cmd);
    return ret;
}

static esp_err_t i2c_write_then_read(uint8_t addr,
                                     const uint8_t *tx, size_t tx_len,
                                     uint8_t *rx, size_t rx_len)
{
    i2c_cmd_handle_t cmd = i2c_cmd_link_create();
    i2c_master_start(cmd);
    i2c_master_write_byte(cmd, (addr << 1) | I2C_MASTER_WRITE, true);
    i2c_master_write(cmd, tx, tx_len, true);
    i2c_master_start(cmd);  /* Repeated start */
    i2c_master_write_byte(cmd, (addr << 1) | I2C_MASTER_READ, true);
    if (rx_len > 1) {
        i2c_master_read(cmd, rx, rx_len - 1, I2C_MASTER_ACK);
    }
    i2c_master_read_byte(cmd, rx + rx_len - 1, I2C_MASTER_NACK);
    i2c_master_stop(cmd);
    esp_err_t ret = i2c_master_cmd_begin(I2C_PORT, cmd, pdMS_TO_TICKS(50));
    i2c_cmd_link_delete(cmd);
    return ret;
}

static uint8_t ccs811_init(void)
{
    uint8_t cmd = CCS811_APP_START;
    if (i2c_write(CCS811_ADDR, &cmd, 1) != ESP_OK) return 0;
    vTaskDelay(pdMS_TO_TICKS(10));

    uint8_t buf[2] = {CCS811_REG_MEAS, 0x10};  /* Mode 1: every 1s */
    return (i2c_write(CCS811_ADDR, buf, 2) == ESP_OK) ? 1U : 0U;
}

static uint16_t ccs811_read_co2(void)
{
    uint8_t reg = CCS811_REG_ALG_RES;
    uint8_t raw[4];
    if (i2c_write_then_read(CCS811_ADDR, &reg, 1, raw, 4) != ESP_OK) return 400;
    uint16_t co2 = ((uint16_t)raw[0] << 8) | raw[1];
    return (co2 < 400 || co2 > 8192) ? 400 : co2;
}

/* ------------------------------------------------------------------ */
/* LDR — ADC1 Channel 6 (GPIO34)                                      */
/* ------------------------------------------------------------------ */
static uint16_t ldr_read_raw(void)
{
    /* 8-sample average — ESP32 ADC có noise cao, averaging giảm jitter */
    uint32_t sum = 0;
    for (int i = 0; i < 8; i++) {
        sum += (uint32_t)adc1_get_raw(LDR_ADC_CHANNEL);
        ets_delay_us(100);
    }
    return (uint16_t)(sum / 8U);
}

/* ------------------------------------------------------------------ */

void SensorTask_Init(void)
{
    /* I2C0: CCS811 trên GPIO21/GPIO22, 100kHz */
    i2c_config_t i2c_conf = {
        .mode             = I2C_MODE_MASTER,
        .sda_io_num       = I2C_SDA,
        .sda_pullup_en    = GPIO_PULLUP_ENABLE,
        .scl_io_num       = I2C_SCL,
        .scl_pullup_en    = GPIO_PULLUP_ENABLE,
        .master.clk_speed = I2C_FREQ_HZ,
    };
    i2c_param_config(I2C_PORT, &i2c_conf);
    i2c_driver_install(I2C_PORT, I2C_MODE_MASTER, 0, 0, 0);

    /* ADC1: GPIO34, 12-bit, attenuation 11dB (range 0-3.3V) */
    adc1_config_width(ADC_WIDTH_BIT_12);
    adc1_config_channel_atten(LDR_ADC_CHANNEL, ADC_ATTEN_DB_12);
}

/* ------------------------------------------------------------------ */

void SensorTask_Run(void *pvParam)
{
    (void)pvParam;
    SensorTask_Init();

    /* DHT22 warmup: DATA phải HIGH ≥2s trước lần đọc đầu.
     * GPIO4 đã được pullup HIGH từ app_main. */
    vTaskDelay(pdMS_TO_TICKS(2000));

    uint8_t ccs811_ok = ccs811_init();
    uint32_t dht_fail_count = 0;

    for (;;) {
        uint8_t temp_int = 0, temp_dec = 0, hum_int = 0, hum_dec = 0;

        static portMUX_TYPE dht_mux = portMUX_INITIALIZER_UNLOCKED;

        /* DHT22 — taskENTER_CRITICAL: disable ngắt hoàn toàn ~25ms
         * để tránh jitter làm sai timing bit-bang 1-wire. */
        taskENTER_CRITICAL(&dht_mux);
        int dht_result = dht22_read(&temp_int, &temp_dec, &hum_int, &hum_dec);
        taskEXIT_CRITICAL(&dht_mux);

        float temperature = 0.0f;
        float humidity = 0.0f;

        if (dht_result != 0) {
            dht_fail_count++;
            if (xSemaphoreTake(xSensorMutex, pdMS_TO_TICKS(50)) == pdTRUE) {
                gSensorState.temperature = -(float)dht_result;  /* Error code âm */
                xSemaphoreGive(xSensorMutex);
            }
            /* Lỗi DHT22 thì không có độ ẩm mới, giữ nguyên giá trị cũ hoặc 0 */
            temperature = -(float)dht_result;
            humidity = 0.0f; 
        } else {
            dht_fail_count = 0;
            /* DHT11: hum = hum_int + hum_dec * 0.1
             *        temp = temp_int + temp_dec * 0.1 */
            temperature = (float)temp_int + ((float)temp_dec / 10.0f);
            humidity    = (float)hum_int + ((float)hum_dec / 10.0f);
        }

        uint16_t co2   = ccs811_ok ? ccs811_read_co2() : 400;
        uint16_t light = ldr_read_raw();

        if (xSemaphoreTake(xSensorMutex, pdMS_TO_TICKS(100)) == pdTRUE) {
            gSensorState.temperature = temperature;
            gSensorState.humidity    = humidity;
            gSensorState.co2_ppm     = co2;
            gSensorState.light_raw   = light;
            xSemaphoreGive(xSensorMutex);
        }

        /* DHT22 cần ≥2s giữa các lần đọc */
        vTaskDelay(pdMS_TO_TICKS(2000));
    }
}
