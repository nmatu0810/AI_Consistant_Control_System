#include "sensor_task.h"
#include "shared_types.h"
#include "stm32f4xx_hal.h"
#include "FreeRTOS.h"
#include "task.h"
#include "semphr.h"
#include <string.h>

/* ------------------------------------------------------------------ */
/* Extern — khai báo trong main.c                                      */
/* ------------------------------------------------------------------ */
extern I2C_HandleTypeDef  hi2c1;
extern ADC_HandleTypeDef  hadc1;
extern SemaphoreHandle_t  xSensorMutex;
extern SensorState_t      gSensorState;

/* ------------------------------------------------------------------ */
/* DHT22 — Bit-bang trên PA4 (KHÔNG dùng PA0 — nút USER)              */
/* ------------------------------------------------------------------ */
#define DHT22_GPIO_PORT   GPIOA
#define DHT22_GPIO_PIN    GPIO_PIN_4

/* DWT cycle counter cho delay microsecond */
static void dht22_delay_us(uint32_t us)
{
    uint32_t start = DWT->CYCCNT;
    uint32_t ticks = us * (SystemCoreClock / 1000000U);
    while ((DWT->CYCCNT - start) < ticks) {}
}

static void dht22_set_output(void)
{
    GPIO_InitTypeDef g = {0};
    g.Pin   = DHT22_GPIO_PIN;
    g.Mode  = GPIO_MODE_OUTPUT_PP;
    g.Pull  = GPIO_NOPULL;
    g.Speed = GPIO_SPEED_FREQ_LOW;
    HAL_GPIO_Init(DHT22_GPIO_PORT, &g);
}

static void dht22_set_input(void)
{
    GPIO_InitTypeDef g = {0};
    g.Pin  = DHT22_GPIO_PIN;
    g.Mode = GPIO_MODE_INPUT;
    g.Pull = GPIO_PULLUP;
    HAL_GPIO_Init(DHT22_GPIO_PORT, &g);
}

/**
 * @return 1 nếu đọc thành công, 0 nếu lỗi (timeout hoặc checksum sai)
 */
static uint8_t dht22_read(float *temp_out, float *hum_out)
{
    uint8_t data[5] = {0};
    uint32_t timeout;

    /* Bước 1: MCU kéo thấp ≥ 1ms để báo hiệu start */
    dht22_set_output();
    HAL_GPIO_WritePin(DHT22_GPIO_PORT, DHT22_GPIO_PIN, GPIO_PIN_RESET);
    dht22_delay_us(1200);
    HAL_GPIO_WritePin(DHT22_GPIO_PORT, DHT22_GPIO_PIN, GPIO_PIN_SET);
    dht22_delay_us(30);
    dht22_set_input();

    /* Bước 2: Chờ DHT response low (~80us) */
    timeout = 10000;
    while (HAL_GPIO_ReadPin(DHT22_GPIO_PORT, DHT22_GPIO_PIN) == GPIO_PIN_SET) {
        if (--timeout == 0) return 0;
    }
    /* Chờ DHT response high (~80us) */
    timeout = 10000;
    while (HAL_GPIO_ReadPin(DHT22_GPIO_PORT, DHT22_GPIO_PIN) == GPIO_PIN_RESET) {
        if (--timeout == 0) return 0;
    }
    /* Chờ DHT response high kết thúc */
    timeout = 10000;
    while (HAL_GPIO_ReadPin(DHT22_GPIO_PORT, DHT22_GPIO_PIN) == GPIO_PIN_SET) {
        if (--timeout == 0) return 0;
    }

    /* Bước 3: Đọc 40 bit (5 byte) */
    for (int byte_i = 0; byte_i < 5; byte_i++) {
        for (int bit_i = 7; bit_i >= 0; bit_i--) {
            /* Chờ low phase (~50us) kết thúc */
            timeout = 10000;
            while (HAL_GPIO_ReadPin(DHT22_GPIO_PORT, DHT22_GPIO_PIN) == GPIO_PIN_RESET) {
                if (--timeout == 0) return 0;
            }
            /* Đo thời gian high: <28us = 0, >50us = 1 */
            dht22_delay_us(40);
            if (HAL_GPIO_ReadPin(DHT22_GPIO_PORT, DHT22_GPIO_PIN) == GPIO_PIN_SET) {
                data[byte_i] |= (1U << bit_i);
                /* Chờ high kết thúc */
                timeout = 10000;
                while (HAL_GPIO_ReadPin(DHT22_GPIO_PORT, DHT22_GPIO_PIN) == GPIO_PIN_SET) {
                    if (--timeout == 0) return 0;
                }
            }
        }
    }

    /* Bước 4: Verify checksum */
    if (data[4] != ((data[0] + data[1] + data[2] + data[3]) & 0xFF)) return 0;

    /* Bước 5: Decode — DHT22 dùng 16-bit có dấu cho temp */
    uint16_t hum_raw  = ((uint16_t)data[0] << 8) | data[1];
    uint16_t temp_raw = ((uint16_t)(data[2] & 0x7F) << 8) | data[3];
    *hum_out  = hum_raw  / 10.0f;
    *temp_out = (data[2] & 0x80) ? -(temp_raw / 10.0f) : (temp_raw / 10.0f);

    return 1;
}

/* ------------------------------------------------------------------ */
/* CCS811 — I2C1, địa chỉ 0x5A                                        */
/* ------------------------------------------------------------------ */
#define CCS811_I2C_ADDR     (0x5A << 1)
#define CCS811_REG_STATUS   0x00
#define CCS811_REG_MEAS     0x01
#define CCS811_REG_ALG_RES  0x02
#define CCS811_APP_START    0xF4

static uint8_t ccs811_init(void)
{
    uint8_t cmd = CCS811_APP_START;
    /* Gửi APP_START */
    if (HAL_I2C_Master_Transmit(&hi2c1, CCS811_I2C_ADDR, &cmd, 1, 50) != HAL_OK) {
        return 0;
    }
    HAL_Delay(10);

    /* Set measurement mode 1 (every 1s) */
    uint8_t buf[2] = {CCS811_REG_MEAS, 0x10};
    return (HAL_I2C_Master_Transmit(&hi2c1, CCS811_I2C_ADDR, buf, 2, 50) == HAL_OK) ? 1U : 0U;
}

static uint16_t ccs811_read_co2(void)
{
    uint8_t reg = CCS811_REG_ALG_RES;
    uint8_t raw[4];

    if (HAL_I2C_Master_Transmit(&hi2c1, CCS811_I2C_ADDR, &reg, 1, 50) != HAL_OK) return 400;
    if (HAL_I2C_Master_Receive(&hi2c1,  CCS811_I2C_ADDR, raw, 4, 50) != HAL_OK)  return 400;

    uint16_t co2 = ((uint16_t)raw[0] << 8) | raw[1];
    return (co2 < 400 || co2 > 8192) ? 400 : co2;
}

/* ------------------------------------------------------------------ */
/* LDR — ADC1 Channel 1 (PA1)                                         */
/* ------------------------------------------------------------------ */
static uint16_t ldr_read_raw(void)
{
    HAL_ADC_Start(&hadc1);
    if (HAL_ADC_PollForConversion(&hadc1, 10) == HAL_OK) {
        return (uint16_t)HAL_ADC_GetValue(&hadc1);
    }
    return 0;
}

/* ------------------------------------------------------------------ */
/* ------------------------------------------------------------------ */

/* ------------------------------------------------------------------ */

void SensorTask_Init(void)
{
    /* Bật DWT cycle counter cho microsecond delay */
    CoreDebug->DEMCR |= CoreDebug_DEMCR_TRCENA_Msk;
    DWT->CYCCNT = 0;
    DWT->CTRL  |= DWT_CTRL_CYCCNTENA_Msk;

    ccs811_init();
}

/* ------------------------------------------------------------------ */

void SensorTask_Run(void *pvParam)
{
    (void)pvParam;
    static uint8_t ccs811_ok = 1;

    /* Đọc thất bại lần đầu → vẫn tiếp tục với giá trị 0 */
    SensorTask_Init();

    for (;;) {
        float temp = 0.0f, hum = 0.0f;
        uint16_t co2   = 400;
        uint16_t light = 0;

        /* DHT22 — giữ giá trị cũ nếu lỗi */
        dht22_read(&temp, &hum);

        /* CCS811 */
        if (ccs811_ok) {
            co2 = ccs811_read_co2();
        }

        /* LDR */
        light = ldr_read_raw();

        /* Ghi vào SensorState dưới Mutex */
        if (xSemaphoreTake(xSensorMutex, pdMS_TO_TICKS(100)) == pdTRUE) {
            gSensorState.temperature = temp;
            gSensorState.humidity    = hum;
            gSensorState.co2_ppm     = co2;
            gSensorState.light_raw   = light;
            xSemaphoreGive(xSensorMutex);
        }

        vTaskDelay(pdMS_TO_TICKS(1000));
    }
}
