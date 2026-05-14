/**
 * test_dht11.c â€” Baremetal DHT11 test, output qua UART (COM4)
 *
 * Fix so vá»›i phiÃªn báº£n cÅ©:
 *   1. Táº¯t SysTick interrupt ngay sau HAL_Init (ngÄƒn FreeRTOS HardFault)
 *   2. HAL_Delay â†’ spin_ms (khÃ´ng phá»¥ thuá»™c SysTick)
 *   3. HAL_UART_Transmit â†’ ghi tháº³ng USART2->DR (khÃ´ng timeout HAL_GetTick)
 *
 * Pinout:
 *   PA2 = USART2 TX  â†’ CP210x RX (COM4)
 *   PA3 = USART2 RX  â† CP210x TX
 *   PA4 = DHT11 Data (cáº§n Ä‘iá»‡n trá»Ÿ pull-up 4.7k~10k lÃªn 3.3V hoáº·c 5V)
 */
#include "esp32f4xx_hal.h"
#include <stdio.h>
#include <string.h>

/* ------------------------------------------------------------------ */
/* Spin delay â€” khÃ´ng phá»¥ thuá»™c SysTick                               */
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
/* DWT microsecond delay â€” cáº§n DWT counter                            */
/* ------------------------------------------------------------------ */
static void delay_us(uint32_t us)
{
    uint32_t start = DWT->CYCCNT;
    uint32_t ticks = us * (SystemCoreClock / 1000000U);
    while ((DWT->CYCCNT - start) < ticks) {}
}

/* ------------------------------------------------------------------ */
/* UART poll transmit â€” ghi tháº³ng vÃ o DR, khÃ´ng dÃ¹ng HAL timeout     */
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
/* Clock Config: HSI 16MHz â€” khÃ´ng chá» HSE (trÃ¡nh deadlock GetTick=0) */
/* UART BRR sáº½ Ä‘Æ°á»£c tÃ­nh theo APB1=16MHz                              */
/* ------------------------------------------------------------------ */
/* Clock: HSE 8MHz â†’ PLL â†’ 168MHz â€” khÃ´ng dÃ¹ng HAL_GetTick (bypass   */
/* deadlock khi SysTick=FreeRTOS chÆ°a start). Táº¥t cáº£ poll flag trá»±c   */
/* tiáº¿p trÃªn thanh ghi RCC, khÃ´ng timeout qua HAL.                    */
/* ------------------------------------------------------------------ */
static void SystemClock_Config(void)
{
    /* --- Flash latency 5WS cho 168MHz trÆ°á»›c khi tÄƒng clock --- */
    FLASH->ACR = FLASH_ACR_PRFTEN | FLASH_ACR_ICEN | FLASH_ACR_DCEN
               | FLASH_ACR_LATENCY_5WS;
    while ((FLASH->ACR & FLASH_ACR_LATENCY) != FLASH_ACR_LATENCY_5WS) {}

    /* --- Báº­t HSE (crystal 8MHz trÃªn board) --- */
    RCC->CR |= RCC_CR_HSEON;
    uint32_t to = 1000000;
    while (!(RCC->CR & RCC_CR_HSERDY)) {
        if (--to == 0) {
            /* HSE fail â†’ fall back HSI 16MHz */
            RCC->CR &= ~RCC_CR_HSEON;
            RCC->CFGR = 0;
            SystemCoreClock = 16000000U;
            return;
        }
    }

    /* --- Cáº¥u hÃ¬nh PLL: HSE/8 Ã— 336 / 2 = 168MHz --- */
    /* PLLM=8, PLLN=336, PLLP=2(00), PLLSRC=HSE, PLLQ=7 */
    RCC->PLLCFGR = (8U  <<  0) |   /* PLLM */
                   (336U <<  6) |   /* PLLN */
                   (0U  << 16) |    /* PLLP = /2 */
                   RCC_PLLCFGR_PLLSRC_HSE |
                   (7U  << 24);     /* PLLQ */

    /* --- Báº­t PLL --- */
    RCC->CR |= RCC_CR_PLLON;
    to = 1000000;
    while (!(RCC->CR & RCC_CR_PLLRDY)) {
        if (--to == 0) { SystemCoreClock = 16000000U; return; }
    }

    /* --- AHB=168, APB1=42, APB2=84 --- */
    RCC->CFGR = RCC_CFGR_HPRE_DIV1 |
                RCC_CFGR_PPRE1_DIV4 |
                RCC_CFGR_PPRE2_DIV2 |
                RCC_CFGR_SW_PLL;    /* Switch SYSCLK â†’ PLL */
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
    /* APB1 = 168MHz/4 = 42MHz khi PLL thÃ nh cÃ´ng, hoáº·c 16MHz náº¿u fallback HSI */
    /* DÃ¹ng 42MHz: BRR = (42000000+57600)/115200 = 365 */
    /* DÃ¹ng 16MHz: BRR = (16000000+57600)/115200 = 139 */
    /* SystemCoreClock Ä‘Æ°á»£c set trong SystemClock_Config */
    uint32_t apb1_clk = (SystemCoreClock == 168000000U) ? 42000000U : 16000000U;
    USART2->BRR = (apb1_clk + 57600U) / 115200U;
    USART2->CR1 = USART_CR1_TE | USART_CR1_RE | USART_CR1_UE;
}

/* ------------------------------------------------------------------ */
/* DHT11 Ä‘á»c â€” bit-bang trÃªn PA4                                      */
/*  Return: 0=OK, 1=NoResp_low, 2=NoResp_high, 3=NoResp_end,         */
/*          4=Bit_timeout, 5=Bit1_timeout, 6=Checksum_fail            */
/* hs_d2l, hs_low, hs_high: handshake timing (Âµs) â€” print SAU call   */
/* ------------------------------------------------------------------ */
static int dht11_read(uint8_t *temp_out, uint8_t *hum_out,
                      uint32_t *hs_d2l, uint32_t *hs_low, uint32_t *hs_high)
{
    uint8_t data[5] = {0};
    GPIO_InitTypeDef g = {0};

    /* ---- BÆ°á»›c 1: MCU kÃ©o tháº¥p â‰¥ 18ms ---- */
    g.Pin   = GPIO_PIN_4;
    g.Mode  = GPIO_MODE_OUTPUT_PP;
    g.Pull  = GPIO_NOPULL;
    g.Speed = GPIO_SPEED_FREQ_LOW;
    HAL_GPIO_Init(GPIOA, &g);

    /* LED Ä‘á» sÃ¡ng = Ä‘ang kÃ©o PA4 xuá»‘ng LOW */
    __HAL_RCC_GPIOD_CLK_ENABLE();
    GPIO_InitTypeDef led = {0};
    led.Pin  = GPIO_PIN_14 | GPIO_PIN_15;
    led.Mode = GPIO_MODE_OUTPUT_PP;
    HAL_GPIO_Init(GPIOD, &led);
    HAL_GPIO_WritePin(GPIOD, GPIO_PIN_14, GPIO_PIN_SET);
    HAL_GPIO_WritePin(GPIOD, GPIO_PIN_15, GPIO_PIN_RESET);

    HAL_GPIO_WritePin(GPIOA, GPIO_PIN_4, GPIO_PIN_RESET);
    delay_us(20000);  /* ChÃ­nh xÃ¡c 20ms â€” DHT11 cáº§n 18-30ms */

    /* ---- BÆ°á»›c 2: Chuyá»ƒn sang INPUT NGAY â€” KHÃ”NG qua OUTPUT_HIGH
     * VÃ¬ náº¿u set OUTPUT_HIGH trÆ°á»›c khi INPUT, ESP32 sáº½ fight vá»›i
     * DHT11 Ä‘ang kÃ©o LOW response â†’ DHT11 confuse, khÃ´ng phÃ¡t data. */
    g.Mode = GPIO_MODE_INPUT;
    g.Pull = GPIO_PULLUP;   /* PULLUP: 40kÎ©//10kÎ© = 8kÎ© â†’ line rise nhanh ~1Âµs.
                             * DHT11 detect cáº¡nh lÃªn cháº¯c cháº¯n hÆ¡n NOPULL.
                             * ESD current ~114ÂµA â€” safe for brief testing. */
    HAL_GPIO_Init(GPIOA, &g);

    HAL_GPIO_WritePin(GPIOD, GPIO_PIN_14, GPIO_PIN_RESET);
    HAL_GPIO_WritePin(GPIOD, GPIO_PIN_15, GPIO_PIN_SET); /* LED xanh = released */

    /* Chá» line lÃªn HIGH (pull-up kÃ©o lÃªn, ~5-10Âµs) */
    uint32_t timeout = 10000;
    while (HAL_GPIO_ReadPin(GPIOA, GPIO_PIN_4) == GPIO_PIN_RESET) {
        if (--timeout == 0) break;
    }

    uint32_t mhz2 = SystemCoreClock / 1000000U;

    /* === Äo handshake timing Ä‘á»ƒ debug === */
    /* Äo delay tá»« release Ä‘áº¿n DHT kÃ©o LOW */
    uint32_t t0_hs = DWT->CYCCNT;
    timeout = 200000;
    while (HAL_GPIO_ReadPin(GPIOA, GPIO_PIN_4) == GPIO_PIN_SET) {
        if (--timeout == 0) { uart_print("  HS1 TIMEOUT\r\n"); return 1; }
    }
    uint32_t d2low = (DWT->CYCCNT - t0_hs) / mhz2;

    /* Äo DHT LOW duration (~80Âµs) */
    uint32_t t1_hs = DWT->CYCCNT;
    timeout = 200000;
    while (HAL_GPIO_ReadPin(GPIOA, GPIO_PIN_4) == GPIO_PIN_RESET) {
        if (--timeout == 0) return 2;
    }
    uint32_t low_dur = (DWT->CYCCNT - t1_hs) / mhz2;

    /* Äo DHT HIGH duration (~80Âµs) */
    uint32_t t2_hs = DWT->CYCCNT;
    timeout = 200000;
    while (HAL_GPIO_ReadPin(GPIOA, GPIO_PIN_4) == GPIO_PIN_SET) {
        if (--timeout == 0) return 3;
    }
    uint32_t hi_dur = (DWT->CYCCNT - t2_hs) / mhz2;

    /* LÆ°u timing â€” KHÃ”NG print á»Ÿ Ä‘Ã¢y (uart_print ~3.6ms â†’ miss 40 bits DHT11!) */
    if (hs_d2l) *hs_d2l = d2low;
    if (hs_low)  *hs_low  = low_dur;
    if (hs_high) *hs_high = hi_dur;


    /* ---- BÆ°á»›c 3: Äá»c 40 bit â€” Classic fixed-delay approach ----
     * Sau rising edge â†’ delay 30Âµs â†’ sample pin:
     *   bit "0" @3.16V: HIGH ~19Âµs â†’ táº¡i 30Âµs Ä‘Ã£ LOW  â†’ Ä‘á»c 0 âœ“
     *   bit "1" @3.16V: HIGH ~50Âµs â†’ táº¡i 30Âµs cÃ²n HIGH â†’ Ä‘á»c 1 âœ“
     * Sau sample: BUá»˜C PHáº¢I chá» pin vá» LOW Ä‘á»ƒ sync cho bit tiáº¿p theo.
     * KhÃ´ng dÃ¹ng pulse measurement (gÃ¢y double-count khi cÃ³ noise).    */
    uint32_t pulse_us[40];
    int bit_idx = 0;
    uint32_t mhz = SystemCoreClock / 1000000U;

    for (int i = 0; i < 5; i++) {
        for (int j = 7; j >= 0; j--) {
            /* 1) Chá» rising edge (káº¿t thÃºc preamble LOW ~50Âµs) */
            timeout = 200000;
            while (HAL_GPIO_ReadPin(GPIOA, GPIO_PIN_4) == GPIO_PIN_RESET) {
                if (--timeout == 0) return 4;
            }

            /* 2) Delay cá»‘ Ä‘á»‹nh 30Âµs â€” sampling point */
            delay_us(30);

            /* 3) Sample + lÆ°u approximate duration Ä‘á»ƒ debug */
            if (HAL_GPIO_ReadPin(GPIOA, GPIO_PIN_4) == GPIO_PIN_SET) {
                data[i] |= (1U << j);      /* bit "1": pin cÃ²n HIGH lÃºc 30Âµs */
                pulse_us[bit_idx++] = 70;  /* placeholder: bit 1 */
            } else {
                pulse_us[bit_idx++] = 19;  /* placeholder: bit 0 */
            }

            /* 4) Báº¯t buá»™c chá» pin vá» LOW â€” Ä‘á»“ng bá»™ cho bit káº¿ tiáº¿p.
             * KHÃ”NG bá» qua bÆ°á»›c nÃ y! Náº¿u bá» â†’ Ä‘á»c nháº§m preamble LOW
             * cá»§a bit N+1 lÃ m rising edge cá»§a bit N+1 tháº­t. */
            timeout = 200000;
            while (HAL_GPIO_ReadPin(GPIOA, GPIO_PIN_4) == GPIO_PIN_SET) {
                if (--timeout == 0) break;  /* bit 1 timeout â€” cháº¥p nháº­n */
            }
        }
    }

    /* ---- BÆ°á»›c 4: Verify checksum â€” in raw bytes + pulses dÃ¹ fail ---- */
    uint8_t sum = data[0] + data[1] + data[2] + data[3];

    /* In 40 pulse widths Ä‘á»ƒ phÃ¢n tÃ­ch threshold */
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

    /* Táº¯t SysTick interrupt â€” ngÄƒn FreeRTOS port.c gÃ¢y HardFault
     * khi scheduler chÆ°a start mÃ  SysTick fire vÃ o xTaskIncrementTick */
    SysTick->CTRL &= ~SysTick_CTRL_TICKINT_Msk;

    SystemClock_Config();

    /* Báº­t DWT counter cho delay_us */
    CoreDebug->DEMCR |= CoreDebug_DEMCR_TRCENA_Msk;
    DWT->CYCCNT = 0;
    DWT->CTRL  |= DWT_CTRL_CYCCNTENA_Msk;

    MX_USART2_Init();
    __HAL_RCC_GPIOA_CLK_ENABLE();  /* Enable clock cho PA4 (DHT11) */

    spin_ms(100);  /* Chá» UART á»•n Ä‘á»‹nh */

    /* == Khá»Ÿi táº¡o PA4 PULLUP ngay tá»« Ä‘áº§u ==
     * DHT11 spec: DATA pháº£i HIGH â‰¥1s trÆ°á»›c láº§n Ä‘á»c Ä‘áº§u tiÃªn.
     * Náº¿u PA4 floating khi board reset â†’ DHT11 tháº¥y LOW â†’ locked state. */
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

    /* DHT11 cáº§n â‰¥1s sau power-on trÆ°á»›c khi Ä‘á»c láº§n Ä‘áº§u */
    delay_us(2000000UL);

    uint32_t loop = 0;
    while (1) {
        uint8_t t = 0, h = 0;
        uint32_t hs_d2l = 0, hs_low = 0, hs_high = 0;

        int result = dht11_read(&t, &h, &hs_d2l, &hs_low, &hs_high);

        /* Print HS timing SAU khi Ä‘á»c xong â€” trÃ¡nh delay lÃ m miss 40 bits */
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

        delay_us(2000000UL);   /* 2 giÃ¢y */
    }
}

/* FreeRTOS stubs â€” middleware Ä‘Æ°á»£c build kÃ¨m nhÆ°ng khÃ´ng sá»­ dá»¥ng */
void vApplicationTickHook(void)          {}
void vApplicationStackOverflowHook(void) {}
void vApplicationGetIdleTaskMemory(void) {}
void vApplicationGetTimerTaskMemory(void){}
