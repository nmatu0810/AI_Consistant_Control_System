"""
PlatformIO extra_script (pre): thêm FreeRTOS middleware từ framework-stm32cubef4.
Dùng pre: để CPPPATH có hiệu lực khi compile user source files.
Dùng ARM_CM3 port (tương thích Cortex-M4 với soft-float, không cần FPU flags).
"""
Import("env")
import os

freertos_src = os.path.join(
    env.PioPlatform().get_package_dir("framework-stm32cubef4"),
    "Middlewares", "Third_Party", "FreeRTOS", "Source"
)

# Thêm include paths — phải trong pre: để user sources nhìn thấy
env.Append(CPPPATH=[
    os.path.join(freertos_src, "include"),
    os.path.join(freertos_src, "portable", "GCC", "ARM_CM3"),
])

# Compile FreeRTOS — ARM_CM3 port tương thích soft-float, không cần -mfpu flags
env.BuildSources(
    os.path.join("$BUILD_DIR", "FreeRTOS_mw"),
    freertos_src,
    src_filter=[
        "-<*>",
        "+<tasks.c>",
        "+<queue.c>",
        "+<list.c>",
        "+<timers.c>",
        "+<event_groups.c>",
        "+<stream_buffer.c>",
        "+<portable/GCC/ARM_CM3/port.c>",
    ]
)
