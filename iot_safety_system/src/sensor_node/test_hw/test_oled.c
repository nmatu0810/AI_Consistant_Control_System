/**
 * test_oled.c â€” BIT-BANG SPI test cho SSD1306 OLED
 *
 * HoÃ n toÃ n KHÃ”NG dÃ¹ng HAL_SPI, KHÃ”NG dÃ¹ng SPI peripheral.
 * Chá»‰ dÃ¹ng GPIO toggle thuáº§n â€” loáº¡i trá»« má»i bug HAL SPI.
 *
 * Pinout:
 *   PA5 = SCK   (Clock)
 *   PA7 = MOSI  (Data)
 *   PB0 = RES   (Reset)
 *   PB1 = DC    (Data/Command)
 *   PB2 = CS    (Chip Select)
 *
 * LED onboard (cháº©n Ä‘oÃ¡n):
 *   PD12 = Xanh lÃ¡  â†’ Code báº¯t Ä‘áº§u
 *   PD13 = Cam      â†’ GPIO init xong
 *   PD14 = Äá»       â†’ OLED init xong
 *   PD14+PD15 nháº¥p nhÃ¡y â†’ Äang fill mÃ n hÃ¬nh
 */
#include "esp32f4xx_hal.h"

/* ------------------------------------------------------------------ */
/* Spin delay â€” khÃ´ng phá»¥ thuá»™c SysTick                               */
/* ------------------------------------------------------------------ */
static void spin_ms(volatile uint32_t ms)
{
    while (ms--) {
        volatile uint32_t i = 28000;
        while (i--) { __NOP(); }
    }
}

/* ------------------------------------------------------------------ */
/* GPIO shorthand                                                      */
/* ------------------------------------------------------------------ */
#define PA5_HIGH() (GPIOA->BSRR = GPIO_PIN_5)
#define PA5_LOW()  (GPIOA->BSRR = (uint32_t)GPIO_PIN_5 << 16)
#define PA7_HIGH() (GPIOA->BSRR = GPIO_PIN_7)
#define PA7_LOW()  (GPIOA->BSRR = (uint32_t)GPIO_PIN_7 << 16)
#define PB0_HIGH() (GPIOB->BSRR = GPIO_PIN_0)
#define PB0_LOW()  (GPIOB->BSRR = (uint32_t)GPIO_PIN_0 << 16)
#define PB1_HIGH() (GPIOB->BSRR = GPIO_PIN_1)
#define PB1_LOW()  (GPIOB->BSRR = (uint32_t)GPIO_PIN_1 << 16)
#define PB2_HIGH() (GPIOB->BSRR = GPIO_PIN_2)
#define PB2_LOW()  (GPIOB->BSRR = (uint32_t)GPIO_PIN_2 << 16)

#define OLED_CLK_H()  PA5_HIGH()
#define OLED_CLK_L()  PA5_LOW()
#define OLED_DAT_H()  PA7_HIGH()
#define OLED_DAT_L()  PA7_LOW()
#define OLED_RST_H()  PB0_HIGH()
#define OLED_RST_L()  PB0_LOW()
#define OLED_DC_H()   PB1_HIGH()   /* DATA mode */
#define OLED_DC_L()   PB1_LOW()    /* CMD mode  */
#define OLED_CS_H()   PB2_HIGH()   /* Deselect  */
#define OLED_CS_L()   PB2_LOW()    /* Select    */

/* LED macros */
#define LED_ON(pin)  (GPIOD->BSRR = (pin))
#define LED_OFF(pin) (GPIOD->BSRR = (uint32_t)(pin) << 16)
#define LED_TOG(pin) (GPIOD->ODR ^= (pin))
#define LED_G  GPIO_PIN_12
#define LED_O  GPIO_PIN_13
#define LED_R  GPIO_PIN_14
#define LED_B  GPIO_PIN_15

/* ------------------------------------------------------------------ */
/* GPIO Init â€” táº¥t cáº£ output push-pull                                 */
/* ------------------------------------------------------------------ */
static void gpio_init(void)
{
    __HAL_RCC_GPIOA_CLK_ENABLE();
    __HAL_RCC_GPIOB_CLK_ENABLE();
    __HAL_RCC_GPIOD_CLK_ENABLE();

    GPIO_InitTypeDef g = {0};
    g.Mode  = GPIO_MODE_OUTPUT_PP;
    g.Pull  = GPIO_NOPULL;
    g.Speed = GPIO_SPEED_FREQ_HIGH;

    /* PA5=SCK, PA7=MOSI */
    g.Pin = GPIO_PIN_5 | GPIO_PIN_7;
    HAL_GPIO_Init(GPIOA, &g);

    /* PB0=RES, PB1=DC, PB2=CS */
    g.Pin = GPIO_PIN_0 | GPIO_PIN_1 | GPIO_PIN_2;
    HAL_GPIO_Init(GPIOB, &g);

    /* PD12-15 LED */
    g.Speed = GPIO_SPEED_FREQ_LOW;
    g.Pin = LED_G | LED_O | LED_R | LED_B;
    HAL_GPIO_Init(GPIOD, &g);

    /* Tráº¡ng thÃ¡i máº·c Ä‘á»‹nh */
    OLED_CLK_H(); OLED_DAT_H();
    OLED_RST_H(); OLED_DC_H(); OLED_CS_H();
}

/* ------------------------------------------------------------------ */
/* Bit-bang SPI: MSB first, CPOL=0, CPHA=0                           */
/* ------------------------------------------------------------------ */
static void spi_write_byte(uint8_t data)
{
    for (int i = 7; i >= 0; i--) {
        OLED_CLK_L();
        if (data & (1 << i)) { OLED_DAT_H(); }
        else                  { OLED_DAT_L(); }
        OLED_CLK_H();
    }
}

/* ------------------------------------------------------------------ */
/* SSD1306 helpers                                                     */
/* ------------------------------------------------------------------ */
static void oled_cmd(uint8_t cmd)
{
    OLED_CS_L();
    OLED_DC_L();         /* Command mode */
    spi_write_byte(cmd);
    OLED_CS_H();
}

static void oled_data_byte(uint8_t data)
{
    OLED_CS_L();
    OLED_DC_H();         /* Data mode */
    spi_write_byte(data);
    OLED_CS_H();
}

static void oled_init(void)
{
    /* Hardware reset â€” kÃ©o tháº¥p 10ms */
    OLED_RST_L();
    spin_ms(10);
    OLED_RST_H();
    spin_ms(100);

    const uint8_t cmds[] = {
        0xAE,
        0xD5, 0x80,
        0xA8, 0x3F,
        0xD3, 0x00,
        0x40,
        0x8D, 0x14,
        0x20, 0x00,
        0xA1,
        0xC8,
        0xDA, 0x12,
        0x81, 0xFF,   /* Max contrast */
        0xD9, 0xF1,
        0xDB, 0x40,
        0xA4,
        0xA6,
        0xAF,         /* Display ON */
    };
    for (uint16_t i = 0; i < sizeof(cmds); i++) {
        oled_cmd(cmds[i]);
    }
}

static void oled_fill(uint8_t pat)
{
    for (uint8_t page = 0; page < 8; page++) {
        oled_cmd(0xB0 | page);
        oled_cmd(0x00);
        oled_cmd(0x10);
        for (uint16_t i = 0; i < 128; i++) {
            oled_data_byte(pat);
        }
    }
}

/* ------------------------------------------------------------------ */
/* main                                                                */
/* ------------------------------------------------------------------ */
int main(void)
{
    HAL_Init();

    /* *** QUAN TRá»ŒNG ***
     * FreeRTOS middleware Ä‘Æ°á»£c build kÃ¨m nhÆ°ng scheduler chÆ°a start.
     * SysTick_Handler trong port.c gá»i xTaskIncrementTick() â†’ pxCurrentTCB=NULL â†’ HardFault.
     * Táº¯t SysTick interrupt Ä‘á»ƒ ngÄƒn crash. DÃ¹ng spin_ms() thay tháº¿. */
    SysTick->CTRL &= ~SysTick_CTRL_TICKINT_Msk;

    /* [STEP 0] Báº­t PD12 xanh â€” xÃ¡c nháº­n vÃ o main */
    __HAL_RCC_GPIOD_CLK_ENABLE();
    GPIO_InitTypeDef g = {0};
    g.Pin  = LED_G; g.Mode = GPIO_MODE_OUTPUT_PP;
    HAL_GPIO_Init(GPIOD, &g);
    LED_ON(LED_G);
    spin_ms(500);

    /* [STEP 1] GPIO init toÃ n bá»™ â€” khÃ´ng SPI peripheral nÃ o */
    gpio_init();
    LED_ON(LED_O);   /* PD13 Cam = GPIO init xong */
    spin_ms(300);

    /* [STEP 2] OLED init qua bit-bang */
    oled_init();
    LED_ON(LED_R);   /* PD14 Äá» = OLED init xong */
    spin_ms(300);

    /* [STEP 3] Fill mÃ n vÃ  nháº¥p nhÃ¡y LED */
    while (1) {
        oled_fill(0xFF);       /* Táº¥t cáº£ pixel sÃ¡ng */
        LED_ON(LED_B);
        LED_OFF(LED_R);
        spin_ms(800);

        oled_fill(0x00);       /* Táº¥t cáº£ pixel táº¯t */
        LED_ON(LED_R);
        LED_OFF(LED_B);
        spin_ms(800);
    }
}

/* FreeRTOS stubs */
void vApplicationTickHook(void)          {}
void vApplicationStackOverflowHook(void) {}
void vApplicationGetIdleTaskMemory(void) {}
void vApplicationGetTimerTaskMemory(void){}
