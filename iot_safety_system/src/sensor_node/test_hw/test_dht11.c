/**
 * test_dht11.c — Baremetal DHT11 test, output qua UART (COM4)
 *
 * Fix so với phiên bản cũ:
 *   1. Tắt SysTick interrupt ngay sau HAL_Init (ngăn FreeRTOS HardFault)
 *   2. HAL_Delay → spin_ms (không phụ thuộc SysTick)
 *   3. HAL_UART_Transmit → ghi thẳng USART2->DR (không timeout HAL_GetTick)
 *
 * Pinout:
 *   PA2 = USART2 TX  → CP210x RX (COM4)
 *   PA3 = USART2 RX  ← CP210x TX
 *   PA4 = DHT11 Data (cần điện trở pull-up 4.7k~10k lên 3.3V hoặc 5V)
 */
#include "stm32f4xx_hal.h"
#include <stdio.h>
#include <string.h>

/* ------------------------------------------------------------------ */
/* Spin delay — không phụ thuộc SysTick                               */
/* ------------------------------------------------------------------ */
static void spin_ms(volatile uint32_t ms)
{
    /* ~168MHz: 28000 iter/ms */
    while (ms--) {
        volatile uint32_t i = 28000;
        while (i--) { __NOP(); }
    }
}

/* ------------------------------------------------------------------ */
/* DWT microsecond delay — cần DWT counter                            */
/* ------------------------------------------------------------------ */
static void delay_us(uint32_t us)
{
    uint32_t start = DWT->CYCCNT;
    uint32_t ticks = us * (SystemCoreClock / 1000000U);
    while ((DWT->CYCCNT - start) < ticks) {}
}

/* ------------------------------------------------------------------ */
/* UART poll transmit — ghi thẳng vào DR, không dùng HAL timeout     */
/* ------------------------------------------------------------------ */
static void uart_print(const char *str)
{
    while (*str) {
        while (!(USART2->SR & USART_SR_TXE)) {}
        USART2->DR = (uint8_t)*str++;
    }
    while (!(USART2->SR & USART_SR_TC)) {}
}

/* ------------------------------------------------------------------ */
/* Clock Config: HSI 16MHz — không chờ HSE (tránh deadlock GetTick=0) */
/* UART BRR sẽ được tính theo APB1=16MHz                              */
/* ------------------------------------------------------------------ */
/* Clock: HSE 8MHz → PLL → 168MHz — không dùng HAL_GetTick (bypass   */
/* deadlock khi SysTick=FreeRTOS chưa start). Tất cả poll flag trực   */
/* tiếp trên thanh ghi RCC, không timeout qua HAL.                    */
/* ------------------------------------------------------------------ */
static void SystemClock_Config(void)
{
    /* --- Flash latency 5WS cho 168MHz trước khi tăng clock --- */
    FLASH->ACR = FLASH_ACR_PRFTEN | FLASH_ACR_ICEN | FLASH_ACR_DCEN
               | FLASH_ACR_LATENCY_5WS;
    while ((FLASH->ACR & FLASH_ACR_LATENCY) != FLASH_ACR_LATENCY_5WS) {}

    /* --- Bật HSE (crystal 8MHz trên board) --- */
    RCC->CR |= RCC_CR_HSEON;
    uint32_t to = 1000000;
    while (!(RCC->CR & RCC_CR_HSERDY)) {
        if (--to == 0) {
            /* HSE fail → fall back HSI 16MHz */
            RCC->CR &= ~RCC_CR_HSEON;
            RCC->CFGR = 0;
            SystemCoreClock = 16000000U;
            return;
        }
    }

    /* --- Cấu hình PLL: HSE/8 × 336 / 2 = 168MHz --- */
    /* PLLM=8, PLLN=336, PLLP=2(00), PLLSRC=HSE, PLLQ=7 */
    RCC->PLLCFGR = (8U  <<  0) |   /* PLLM */
                   (336U <<  6) |   /* PLLN */
                   (0U  << 16) |    /* PLLP = /2 */
                   RCC_PLLCFGR_PLLSRC_HSE |
                   (7U  << 24);     /* PLLQ */

    /* --- Bật PLL --- */
    RCC->CR |= RCC_CR_PLLON;
    to = 1000000;
    while (!(RCC->CR & RCC_CR_PLLRDY)) {
        if (--to == 0) { SystemCoreClock = 16000000U; return; }
    }

    /* --- AHB=168, APB1=42, APB2=84 --- */
    RCC->CFGR = RCC_CFGR_HPRE_DIV1 |
                RCC_CFGR_PPRE1_DIV4 |
                RCC_CFGR_PPRE2_DIV2 |
                RCC_CFGR_SW_PLL;    /* Switch SYSCLK → PLL */
    while ((RCC->CFGR & RCC_CFGR_SWS) != RCC_CFGR_SWS_PLL) {}

    SystemCoreClock = 168000000U;
}


/* ------------------------------------------------------------------ */
/* USART2 Init: PA2=TX, PA3=RX, 115200                               */
/* ------------------------------------------------------------------ */
static void MX_USART2_Init(void)
{
    __HAL_RCC_USART2_CLK_ENABLE();
    __HAL_RCC_GPIOA_CLK_ENABLE();

    GPIO_InitTypeDef g = {0};
    g.Pin       = GPIO_PIN_2 | GPIO_PIN_3;
    g.Mode      = GPIO_MODE_AF_PP;
    g.Pull      = GPIO_NOPULL;
    g.Speed     = GPIO_SPEED_FREQ_VERY_HIGH;
    g.Alternate = GPIO_AF7_USART2;
    HAL_GPIO_Init(GPIOA, &g);

    USART2->CR1 = 0;
    /* APB1 = 168MHz/4 = 42MHz khi PLL thành công, hoặc 16MHz nếu fallback HSI */
    /* Dùng 42MHz: BRR = (42000000+57600)/115200 = 365 */
    /* Dùng 16MHz: BRR = (16000000+57600)/115200 = 139 */
    /* SystemCoreClock được set trong SystemClock_Config */
    uint32_t apb1_clk = (SystemCoreClock == 168000000U) ? 42000000U : 16000000U;
    USART2->BRR = (apb1_clk + 57600U) / 115200U;
    USART2->CR1 = USART_CR1_TE | USART_CR1_RE | USART_CR1_UE;
}

/* ------------------------------------------------------------------ */
/* DHT11 đọc — bit-bang trên PA4                                      */
/*  Return: 0=OK, 1=NoResp_low, 2=NoResp_high, 3=NoResp_end,         */
/*          4=Bit_timeout, 5=Bit1_timeout, 6=Checksum_fail            */
/* hs_d2l, hs_low, hs_high: handshake timing (µs) — print SAU call   */
/* ------------------------------------------------------------------ */
static int dht11_read(uint8_t *temp_out, uint8_t *hum_out,
                      uint32_t *hs_d2l, uint32_t *hs_low, uint32_t *hs_high)
{
    uint8_t data[5] = {0};
    GPIO_InitTypeDef g = {0};

    /* ---- Bước 1: MCU kéo thấp ≥ 18ms ---- */
    g.Pin   = GPIO_PIN_4;
    g.Mode  = GPIO_MODE_OUTPUT_PP;
    g.Pull  = GPIO_NOPULL;
    g.Speed = GPIO_SPEED_FREQ_LOW;
    HAL_GPIO_Init(GPIOA, &g);

    /* LED đỏ sáng = đang kéo PA4 xuống LOW */
    __HAL_RCC_GPIOD_CLK_ENABLE();
    GPIO_InitTypeDef led = {0};
    led.Pin  = GPIO_PIN_14 | GPIO_PIN_15;
    led.Mode = GPIO_MODE_OUTPUT_PP;
    HAL_GPIO_Init(GPIOD, &led);
    HAL_GPIO_WritePin(GPIOD, GPIO_PIN_14, GPIO_PIN_SET);
    HAL_GPIO_WritePin(GPIOD, GPIO_PIN_15, GPIO_PIN_RESET);

    HAL_GPIO_WritePin(GPIOA, GPIO_PIN_4, GPIO_PIN_RESET);
    delay_us(20000);  /* Chính xác 20ms — DHT11 cần 18-30ms */

    /* ---- Bước 2: Chuyển sang INPUT NGAY — KHÔNG qua OUTPUT_HIGH
     * Vì nếu set OUTPUT_HIGH trước khi INPUT, STM32 sẽ fight với
     * DHT11 đang kéo LOW response → DHT11 confuse, không phát data. */
    g.Mode = GPIO_MODE_INPUT;
    g.Pull = GPIO_PULLUP;   /* PULLUP: 40kΩ//10kΩ = 8kΩ → line rise nhanh ~1µs.
                             * DHT11 detect cạnh lên chắc chắn hơn NOPULL.
                             * ESD current ~114µA — safe for brief testing. */
    HAL_GPIO_Init(GPIOA, &g);

    HAL_GPIO_WritePin(GPIOD, GPIO_PIN_14, GPIO_PIN_RESET);
    HAL_GPIO_WritePin(GPIOD, GPIO_PIN_15, GPIO_PIN_SET); /* LED xanh = released */

    /* Chờ line lên HIGH (pull-up kéo lên, ~5-10µs) */
    uint32_t timeout = 10000;
    while (HAL_GPIO_ReadPin(GPIOA, GPIO_PIN_4) == GPIO_PIN_RESET) {
        if (--timeout == 0) break;
    }

    uint32_t mhz2 = SystemCoreClock / 1000000U;

    /* === Đo handshake timing để debug === */
    /* Đo delay từ release đến DHT kéo LOW */
    uint32_t t0_hs = DWT->CYCCNT;
    timeout = 200000;
    while (HAL_GPIO_ReadPin(GPIOA, GPIO_PIN_4) == GPIO_PIN_SET) {
        if (--timeout == 0) { uart_print("  HS1 TIMEOUT\r\n"); return 1; }
    }
    uint32_t d2low = (DWT->CYCCNT - t0_hs) / mhz2;

    /* Đo DHT LOW duration (~80µs) */
    uint32_t t1_hs = DWT->CYCCNT;
    timeout = 200000;
    while (HAL_GPIO_ReadPin(GPIOA, GPIO_PIN_4) == GPIO_PIN_RESET) {
        if (--timeout == 0) return 2;
    }
    uint32_t low_dur = (DWT->CYCCNT - t1_hs) / mhz2;

    /* Đo DHT HIGH duration (~80µs) */
    uint32_t t2_hs = DWT->CYCCNT;
    timeout = 200000;
    while (HAL_GPIO_ReadPin(GPIOA, GPIO_PIN_4) == GPIO_PIN_SET) {
        if (--timeout == 0) return 3;
    }
    uint32_t hi_dur = (DWT->CYCCNT - t2_hs) / mhz2;

    /* Lưu timing — KHÔNG print ở đây (uart_print ~3.6ms → miss 40 bits DHT11!) */
    if (hs_d2l) *hs_d2l = d2low;
    if (hs_low)  *hs_low  = low_dur;
    if (hs_high) *hs_high = hi_dur;


    /* ---- Bước 3: Đọc 40 bit — Classic fixed-delay approach ----
     * Sau rising edge → delay 30µs → sample pin:
     *   bit "0" @3.16V: HIGH ~19µs → tại 30µs đã LOW  → đọc 0 ✓
     *   bit "1" @3.16V: HIGH ~50µs → tại 30µs còn HIGH → đọc 1 ✓
     * Sau sample: BUỘC PHẢI chờ pin về LOW để sync cho bit tiếp theo.
     * Không dùng pulse measurement (gây double-count khi có noise).    */
    uint32_t pulse_us[40];
    int bit_idx = 0;
    uint32_t mhz = SystemCoreClock / 1000000U;

    for (int i = 0; i < 5; i++) {
        for (int j = 7; j >= 0; j--) {
            /* 1) Chờ rising edge (kết thúc preamble LOW ~50µs) */
            timeout = 200000;
            while (HAL_GPIO_ReadPin(GPIOA, GPIO_PIN_4) == GPIO_PIN_RESET) {
                if (--timeout == 0) return 4;
            }

            /* 2) Delay cố định 30µs — sampling point */
            delay_us(30);

            /* 3) Sample + lưu approximate duration để debug */
            if (HAL_GPIO_ReadPin(GPIOA, GPIO_PIN_4) == GPIO_PIN_SET) {
                data[i] |= (1U << j);      /* bit "1": pin còn HIGH lúc 30µs */
                pulse_us[bit_idx++] = 70;  /* placeholder: bit 1 */
            } else {
                pulse_us[bit_idx++] = 19;  /* placeholder: bit 0 */
            }

            /* 4) Bắt buộc chờ pin về LOW — đồng bộ cho bit kế tiếp.
             * KHÔNG bỏ qua bước này! Nếu bỏ → đọc nhầm preamble LOW
             * của bit N+1 làm rising edge của bit N+1 thật. */
            timeout = 200000;
            while (HAL_GPIO_ReadPin(GPIOA, GPIO_PIN_4) == GPIO_PIN_SET) {
                if (--timeout == 0) break;  /* bit 1 timeout — chấp nhận */
            }
        }
    }

    /* ---- Bước 4: Verify checksum — in raw bytes + pulses dù fail ---- */
    uint8_t sum = data[0] + data[1] + data[2] + data[3];

    /* In 40 pulse widths để phân tích threshold */
    char dbg[16];
    uart_print("  Pulses(us):");
    for (int k = 0; k < 40; k++) {
        snprintf(dbg, sizeof(dbg), "%3lu", pulse_us[k]);
        uart_print(dbg);
        if (k == 7 || k == 15 || k == 23 || k == 31) uart_print("|");
        else if (k < 39) uart_print(",");
    }
    snprintf(dbg, sizeof(dbg), "  cs=%02X vs %02X\r\n",
             data[4], sum & 0xFF);
    uart_print(dbg);

    if (data[4] != (sum & 0xFF)) return 6;

    *hum_out  = data[0];
    *temp_out = data[2];
    return 0;
}

/* ------------------------------------------------------------------ */
/* main                                                                */
/* ------------------------------------------------------------------ */
int main(void)
{
    HAL_Init();

    /* Tắt SysTick interrupt — ngăn FreeRTOS port.c gây HardFault
     * khi scheduler chưa start mà SysTick fire vào xTaskIncrementTick */
    SysTick->CTRL &= ~SysTick_CTRL_TICKINT_Msk;

    SystemClock_Config();

    /* Bật DWT counter cho delay_us */
    CoreDebug->DEMCR |= CoreDebug_DEMCR_TRCENA_Msk;
    DWT->CYCCNT = 0;
    DWT->CTRL  |= DWT_CTRL_CYCCNTENA_Msk;

    MX_USART2_Init();
    __HAL_RCC_GPIOA_CLK_ENABLE();  /* Enable clock cho PA4 (DHT11) */

    spin_ms(100);  /* Chờ UART ổn định */

    /* == Khởi tạo PA4 PULLUP ngay từ đầu ==
     * DHT11 spec: DATA phải HIGH ≥1s trước lần đọc đầu tiên.
     * Nếu PA4 floating khi board reset → DHT11 thấy LOW → locked state. */
    {
        GPIO_InitTypeDef g0 = {0};
        g0.Pin   = GPIO_PIN_4;
        g0.Mode  = GPIO_MODE_INPUT;
        g0.Pull  = GPIO_PULLUP;
        g0.Speed = GPIO_SPEED_FREQ_LOW;
        HAL_GPIO_Init(GPIOA, &g0);
    }

    uart_print("\r\n\r\n=== TEST DHT11 (PA4) ===\r\n");
    uart_print("Format: [OK] Temp=XXC Hum=XX%  hoac [ERR] code\r\n");
    uart_print("  (waiting 2s for DHT11 startup...)\r\n\r\n");

    /* DHT11 cần ≥1s sau power-on trước khi đọc lần đầu */
    delay_us(2000000UL);

    uint32_t loop = 0;
    while (1) {
        uint8_t t = 0, h = 0;
        uint32_t hs_d2l = 0, hs_low = 0, hs_high = 0;

        int result = dht11_read(&t, &h, &hs_d2l, &hs_low, &hs_high);

        /* Print HS timing SAU khi đọc xong — tránh delay làm miss 40 bits */
        char hs[72];
        snprintf(hs, sizeof(hs),
                 "  HS d2L=%lu L=%lu H=%lu us (expect ~30 ~80 ~80)\r\n",
                 hs_d2l, hs_low, hs_high);
        uart_print(hs);

        char msg[80];
        if (result == 0) {
            snprintf(msg, sizeof(msg),
                     "[%4lu] *** OK *** Temp=%u C  Hum=%u%%\r\n", loop, t, h);
        } else {
            snprintf(msg, sizeof(msg),
                     "[%4lu] ERR code=%d (1=noResp 6=checksum)\r\n", loop, result);
        }
        uart_print(msg);
        loop++;

        delay_us(2000000UL);   /* 2 giây */
    }
}

/* FreeRTOS stubs — middleware được build kèm nhưng không sử dụng */
void vApplicationTickHook(void)          {}
void vApplicationStackOverflowHook(void) {}
void vApplicationGetIdleTaskMemory(void) {}
void vApplicationGetTimerTaskMemory(void){}
