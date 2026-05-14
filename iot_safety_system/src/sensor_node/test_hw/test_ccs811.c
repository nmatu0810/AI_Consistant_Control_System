#include "esp32f4xx_hal.h"
#include <stdio.h>
#include <string.h>

UART_HandleTypeDef huart2;
I2C_HandleTypeDef hi2c1;

void SystemClock_Config(void) {
    RCC_OscInitTypeDef osc = {0};
    osc.OscillatorType = RCC_OSCILLATORTYPE_HSE;
    osc.HSEState       = RCC_HSE_ON;
    osc.PLL.PLLState   = RCC_PLL_ON;
    osc.PLL.PLLSource  = RCC_PLLSOURCE_HSE;
    osc.PLL.PLLM       = 8;
    osc.PLL.PLLN       = 336;
    osc.PLL.PLLP       = RCC_PLLP_DIV2;
    osc.PLL.PLLQ       = 7;
    HAL_RCC_OscConfig(&osc);

    RCC_ClkInitTypeDef clk = {0};
    clk.ClockType      = RCC_CLOCKTYPE_SYSCLK | RCC_CLOCKTYPE_HCLK | RCC_CLOCKTYPE_PCLK1 | RCC_CLOCKTYPE_PCLK2;
    clk.SYSCLKSource   = RCC_SYSCLKSOURCE_PLLCLK;
    clk.AHBCLKDivider  = RCC_SYSCLK_DIV1;
    clk.APB1CLKDivider = RCC_HCLK_DIV4;
    clk.APB2CLKDivider = RCC_HCLK_DIV2;
    HAL_RCC_ClockConfig(&clk, FLASH_LATENCY_5);
}

static void MX_USART2_Init(void) {
    __HAL_RCC_USART2_CLK_ENABLE();
    __HAL_RCC_GPIOA_CLK_ENABLE();
    GPIO_InitTypeDef g = {0};
    g.Pin       = GPIO_PIN_2 | GPIO_PIN_3;
    g.Mode      = GPIO_MODE_AF_PP;
    g.Pull      = GPIO_NOPULL;
    g.Speed     = GPIO_SPEED_FREQ_VERY_HIGH;
    g.Alternate = GPIO_AF7_USART2;
    HAL_GPIO_Init(GPIOA, &g);

    huart2.Instance = USART2;
    huart2.Init.BaudRate = 115200;
    huart2.Init.WordLength = UART_WORDLENGTH_8B;
    huart2.Init.StopBits = UART_STOPBITS_1;
    huart2.Init.Parity = UART_PARITY_NONE;
    huart2.Init.Mode = UART_MODE_TX_RX;
    huart2.Init.HwFlowCtl = UART_HWCONTROL_NONE;
    huart2.Init.OverSampling = UART_OVERSAMPLING_16;
    HAL_UART_Init(&huart2);
}

static void MX_I2C1_Init(void) {
    __HAL_RCC_I2C1_CLK_ENABLE();
    __HAL_RCC_GPIOB_CLK_ENABLE();
    GPIO_InitTypeDef g = {0};
    g.Pin       = GPIO_PIN_6 | GPIO_PIN_7;
    g.Mode      = GPIO_MODE_AF_OD;
    g.Pull      = GPIO_NOPULL;
    g.Speed     = GPIO_SPEED_FREQ_LOW;
    g.Alternate = GPIO_AF4_I2C1;
    HAL_GPIO_Init(GPIOB, &g);

    hi2c1.Instance = I2C1;
    hi2c1.Init.ClockSpeed = 100000;
    hi2c1.Init.DutyCycle = I2C_DUTYCYCLE_2;
    hi2c1.Init.OwnAddress1 = 0;
    hi2c1.Init.AddressingMode = I2C_ADDRESSINGMODE_7BIT;
    HAL_I2C_Init(&hi2c1);
}

void uart_print(char* str) {
    HAL_UART_Transmit(&huart2, (uint8_t*)str, strlen(str), 1000);
}

int main(void) {
    HAL_Init();
    SystemClock_Config();
    MX_USART2_Init();
    MX_I2C1_Init();
    
    char msg[64];
    uart_print("\n\n--- TEST CCS811 START ---\n");

    uint8_t addr = 0x5A << 1;
    uint8_t cmd = 0xF4; // APP_START
    
    if (HAL_I2C_Master_Transmit(&hi2c1, addr, &cmd, 1, 100) != HAL_OK) {
        uart_print("ERROR: Device not found or WAKE pin not GND!\n");
        while(1) { HAL_Delay(1000); }
    }
    HAL_Delay(10);
    
    uint8_t init_cmd[2] = {0x01, 0x10}; // Measurement mode 1
    HAL_I2C_Master_Transmit(&hi2c1, addr, init_cmd, 2, 100);
    uart_print("INIT OK. Reading Data...\n");

    while(1) {
        uint8_t reg = 0x02; // ALG_RESULT_DATA
        uint8_t raw[4] = {0};
        
        HAL_I2C_Master_Transmit(&hi2c1, addr, &reg, 1, 50);
        HAL_Delay(1); // Give it a tiny bit to prepare
        
        if (HAL_I2C_Master_Receive(&hi2c1, addr, raw, 4, 100) == HAL_OK) {
            uint16_t co2 = (raw[0] << 8) | raw[1];
            uint16_t tvoc = (raw[2] << 8) | raw[3];
            sprintf(msg, "CO2: %u ppm, TVOC: %u ppb\n", co2, tvoc);
            uart_print(msg);
        } else {
            uart_print("Read Failed. Module sleep?\n");
        }
        HAL_Delay(2000);
    }
}
void vApplicationTickHook(void){HAL_IncTick();} void vApplicationStackOverflowHook(void){} void vApplicationGetIdleTaskMemory(void){} void vApplicationGetTimerTaskMemory(void){}




