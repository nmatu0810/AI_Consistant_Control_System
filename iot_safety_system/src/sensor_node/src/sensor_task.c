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
/* DHT11 — Bit-bang trên PA4 (KHÔNG dùng PA0 — nút USER)              */
/* ------------------------------------------------------------------ */
#define DHT11_GPIO_PORT   GPIOA
#define DHT11_GPIO_PIN    GPIO_PIN_4

/* DWT microsecond delay — KHÔNG thay bằng vTaskDelay (quá thô)       */
static void delay_us(uint32_t us)
{
    uint32_t start = DWT->CYCCNT;
    uint32_t ticks = us * (SystemCoreClock / 1000000U);
    while ((DWT->CYCCNT - start) < ticks) {}
}

/**
 * dht11_read — đọc DHT11 trên PA4.
 * KHÔNG gọi uart_print/log bên trong — gây miss 40 bits.
 * @return 0=OK, 1=NoResp_low, 2=NoResp_high, 3=NoResp_end,
 *         4=Bit_timeout, 6=Checksum_fail
 */
static int dht11_read(uint8_t *temp_out, uint8_t *hum_out)
{
    uint8_t data[5] = {0};
    GPIO_InitTypeDef g = {0};
    uint32_t timeout;

    /* Bước 1: MCU kéo thấp 20ms — DHT11 cần 18–30ms */
    g.Pin   = DHT11_GPIO_PIN;
    g.Mode  = GPIO_MODE_OUTPUT_PP;
    g.Pull  = GPIO_NOPULL;
    g.Speed = GPIO_SPEED_FREQ_LOW;
    HAL_GPIO_Init(DHT11_GPIO_PORT, &g);
    HAL_GPIO_WritePin(DHT11_GPIO_PORT, DHT11_GPIO_PIN, GPIO_PIN_RESET);
    delay_us(20000);

    /* Bước 2: Chuyển sang INPUT+PULLUP ngay — KHÔNG qua OUTPUT_HIGH.
     * Nếu set OUTPUT_HIGH trước INPUT → fight với DHT11 đang kéo LOW
     * → DHT11 confuse, không phát data. */
    g.Mode = GPIO_MODE_INPUT;
    g.Pull = GPIO_PULLUP;
    HAL_GPIO_Init(DHT11_GPIO_PORT, &g);

    /* Chờ line lên HIGH (pull-up kéo lên ~5–10µs) */
    timeout = 10000;
    while (HAL_GPIO_ReadPin(DHT11_GPIO_PORT, DHT11_GPIO_PIN) == GPIO_PIN_RESET) {
        if (--timeout == 0) break;
    }

    /* Handshake: chờ DHT kéo LOW (~30µs sau release) */
    timeout = 200000;
    while (HAL_GPIO_ReadPin(DHT11_GPIO_PORT, DHT11_GPIO_PIN) == GPIO_PIN_SET) {
        if (--timeout == 0) return 1;
    }
    /* Chờ DHT LOW kết thúc (~80µs) */
    timeout = 200000;
    while (HAL_GPIO_ReadPin(DHT11_GPIO_PORT, DHT11_GPIO_PIN) == GPIO_PIN_RESET) {
        if (--timeout == 0) return 2;
    }
    /* Chờ DHT HIGH kết thúc (~80µs) */
    timeout = 200000;
    while (HAL_GPIO_ReadPin(DHT11_GPIO_PORT, DHT11_GPIO_PIN) == GPIO_PIN_SET) {
        if (--timeout == 0) return 3;
    }

    /* Bước 3: Đọc 40 bit — fixed-delay 30µs approach.
     * bit "0": HIGH ~19µs → tại 30µs đã LOW  → đọc 0
     * bit "1": HIGH ~50µs → tại 30µs còn HIGH → đọc 1    */
    for (int i = 0; i < 5; i++) {
        for (int j = 7; j >= 0; j--) {
            /* Chờ rising edge (kết thúc preamble LOW ~50µs) */
            timeout = 200000;
            while (HAL_GPIO_ReadPin(DHT11_GPIO_PORT, DHT11_GPIO_PIN) == GPIO_PIN_RESET) {
                if (--timeout == 0) return 4;
            }
            /* Sampling point: delay 30µs */
            delay_us(30);
            /* Sample: bit 1 nếu pin còn HIGH */
            if (HAL_GPIO_ReadPin(DHT11_GPIO_PORT, DHT11_GPIO_PIN) == GPIO_PIN_SET) {
                data[i] |= (1U << j);
            }
            /* Bắt buộc chờ pin về LOW để sync cho bit kế tiếp */
            timeout = 200000;
            while (HAL_GPIO_ReadPin(DHT11_GPIO_PORT, DHT11_GPIO_PIN) == GPIO_PIN_SET) {
                if (--timeout == 0) break;
            }
        }
    }

    /* Bước 4: Verify checksum */
    uint8_t sum = data[0] + data[1] + data[2] + data[3];
    if (data[4] != (sum & 0xFF)) return 6;

    /* Bước 5: Decode — DHT11 trả về uint8_t trực tiếp (không /10) */
    *hum_out  = data[0];
    *temp_out = data[2];
    return 0;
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
    vTaskDelay(pdMS_TO_TICKS(10));  /* Dùng vTaskDelay, KHÔNG HAL_Delay (có thể hang) */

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

void SensorTask_Init(void)
{
    /* Bật DWT cycle counter cho microsecond delay */
    CoreDebug->DEMCR |= CoreDebug_DEMCR_TRCENA_Msk;
    DWT->CYCCNT = 0;
    DWT->CTRL  |= DWT_CTRL_CYCCNTENA_Msk;

    /* Init PA4 = INPUT + PULLUP TRƯỚC scheduler.
     * DHT11 spec: DATA phải HIGH ≥1s trước lần đọc đầu.
     * Nếu PA4 floating khi board reset → DHT11 thấy LOW → locked state. */
    __HAL_RCC_GPIOA_CLK_ENABLE();
    GPIO_InitTypeDef g = {0};
    g.Pin   = DHT11_GPIO_PIN;
    g.Mode  = GPIO_MODE_INPUT;
    g.Pull  = GPIO_PULLUP;
    g.Speed = GPIO_SPEED_FREQ_LOW;
    HAL_GPIO_Init(DHT11_GPIO_PORT, &g);
}

/* ------------------------------------------------------------------ */

void SensorTask_Run(void *pvParam)
{
    (void)pvParam;

    /* SensorTask_Init() đã được gọi trong main() trước scheduler.
     * Không gọi lại ở đây để tránh reset DWT->CYCCNT khi đang chạy. */

    uint8_t ccs811_ok = ccs811_init();

    /* DHT11 warmup (2s) ĐÃ xảy ra trong main() qua HAL_Delay(2000)
     * trước khi vTaskStartScheduler(). Không cần delay thêm ở đây. */

    uint32_t dht_fail_count = 0;

    for (;;) {
        uint8_t dht_temp = 0, dht_hum = 0;

        /* DHT11 — taskENTER_CRITICAL: disable IRQ hoàn toàn 24ms
         * (điều kiện giống test firmware đã hoạt động thành công).
         * vTaskSuspendAll không đủ — USART2 IRQ vẫn có thể gây jitter. */
        taskENTER_CRITICAL();
        int dht_result = dht11_read(&dht_temp, &dht_hum);
        taskEXIT_CRITICAL();

        if (dht_result != 0) {
            dht_fail_count++;
            /* DEBUG: ghi error code vào temperature dưới dạng số âm
             * Đọc DATA frame: temp=-1 → NoResp_low, -2 → NoResp_high,
             *                  -3 → NoResp_end, -4 → Bit_timeout, -6 → Checksum */
            if (xSemaphoreTake(xSensorMutex, pdMS_TO_TICKS(50)) == pdTRUE) {
                gSensorState.temperature = -(float)dht_result;
                xSemaphoreGive(xSensorMutex);
            }
            /* DHT11 spec: ≥1s giữa các lần đọc */
            vTaskDelay(pdMS_TO_TICKS(1000));
            continue;
        }

        dht_fail_count = 0;  /* Reset counter khi OK */

        uint16_t co2   = 400;
        uint16_t light = 0;

        /* CCS811 */
        if (ccs811_ok) {
            co2 = ccs811_read_co2();
        }

        /* LDR */
        light = ldr_read_raw();

        /* Ghi vào SensorState dưới Mutex */
        if (xSemaphoreTake(xSensorMutex, pdMS_TO_TICKS(100)) == pdTRUE) {
            gSensorState.temperature = (float)dht_temp;
            gSensorState.humidity    = (float)dht_hum;
            gSensorState.co2_ppm     = co2;
            gSensorState.light_raw   = light;
            xSemaphoreGive(xSensorMutex);
        }

        /* DHT11 cần ≥2s giữa các lần đọc */
        vTaskDelay(pdMS_TO_TICKS(2000));
    }
}
