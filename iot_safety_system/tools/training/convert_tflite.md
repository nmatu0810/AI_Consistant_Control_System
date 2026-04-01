PS D:\VKU\iot_safety_system> .\venv\Scripts\python.exe tools\training\export_tflite.py --model src\edge_gateway\models\model.h5 --quant dynamic
>> 
WARNING: All log messages before absl::InitializeLog() is called are written to STDERR
I0000 00:00:1774974664.253311   11000 port.cc:153] oneDNN custom operations are on. You may see slightly different numerical results due to floating-point round-off errors from different computation orders. To turn them off, set the environment variable `TF_ENABLE_ONEDNN_OPTS=0`.
WARNING: All log messages before absl::InitializeLog() is called are written to STDERR
I0000 00:00:1774974668.787546   11000 port.cc:153] oneDNN custom operations are on. You may see slightly different numerical results due to floating-point round-off errors from different computation orders. To turn them off, set the environment variable `TF_ENABLE_ONEDNN_OPTS=0`.
Loading model from: src\edge_gateway\models\model.h5
I0000 00:00:1774974672.697412   11000 cpu_feature_guard.cc:227] This TensorFlow binary is optimized to use available CPU instructions in performance-critical operations.
To enable the following instructions: SSE3 SSE4.1 SSE4.2 AVX AVX2 FMA, in other operations, rebuild TensorFlow with the appropriate compiler flags.
Model: "functional"
┏━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━━━━━━━┓
┃ Layer (type)                    ┃ Output Shape            ┃       Param # ┃    
┡━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━━┩    
│ sensor_window (InputLayer)      │ (None, 10, 4)           │             0 │    
├─────────────────────────────────┼─────────────────────────┼───────────────┤    
│ lstm1 (LSTM)                    │ (None, 64)              │        17,664 │    
├─────────────────────────────────┼─────────────────────────┼───────────────┤    
│ dropout (Dropout)               │ (None, 64)              │             0 │    
├─────────────────────────────────┼─────────────────────────┼───────────────┤    
│ dense1 (Dense)                  │ (None, 32)              │         2,080 │    
├─────────────────────────────────┼─────────────────────────┼───────────────┤    
│ output (Dense)                  │ (None, 2)               │            66 │    
└─────────────────────────────────┴─────────────────────────┴───────────────┘    
 Total params: 19,810 (77.38 KB)
 Trainable params: 19,810 (77.38 KB)
 Non-trainable params: 0 (0.00 B)
Input shape:  (None, 10, 4)
Output shape: (None, 2)
Chế độ: Dynamic-range quantization

Converting...
Saved artifact at 'C:\Users\tuant\AppData\Local\Temp\tmpy2bkgq0k'. The following endpoints are available:

* Endpoint 'serve'
  args_0 (POSITIONAL_ONLY): TensorSpec(shape=(None, 10, 4), dtype=tf.float32, name='sensor_window')
Output Type:
  TensorSpec(shape=(None, 2), dtype=tf.float32, name=None)
Captures:
  1716849371728: TensorSpec(shape=(), dtype=tf.resource, name=None)
  1716363411280: TensorSpec(shape=(), dtype=tf.resource, name=None)
  1716849372304: TensorSpec(shape=(), dtype=tf.resource, name=None)
  1716849373648: TensorSpec(shape=(), dtype=tf.resource, name=None)
  1716849371536: TensorSpec(shape=(), dtype=tf.resource, name=None)
  1716849372496: TensorSpec(shape=(), dtype=tf.resource, name=None)
  1716849374032: TensorSpec(shape=(), dtype=tf.resource, name=None)
W0000 00:00:1774974673.822846   11000 tf_tfl_flatbuffer_helpers.cc:364] Ignored output_format.
W0000 00:00:1774974673.823242   11000 tf_tfl_flatbuffer_helpers.cc:367] Ignored drop_control_dependency.
I0000 00:00:1774974673.825076   11000 reader.cc:83] Reading SavedModel from: C:\Users\tuant\AppData\Local\Temp\tmpy2bkgq0k
I0000 00:00:1774974673.827051   11000 reader.cc:52] Reading meta graph with tags { serve }
I0000 00:00:1774974673.827266   11000 reader.cc:147] Reading SavedModel debug info (if present) from: C:\Users\tuant\AppData\Local\Temp\tmpy2bkgq0k
I0000 00:00:1774974673.840596   11000 mlir_graph_optimization_pass.cc:437] MLIR V1 optimization pass is not enabled
I0000 00:00:1774974673.842407   11000 loader.cc:236] Restoring SavedModel bundle.
I0000 00:00:1774974673.907632   11000 loader.cc:220] Running initialization op on SavedModel bundle at path: C:\Users\tuant\AppData\Local\Temp\tmpy2bkgq0k        
I0000 00:00:1774974673.927509   11000 loader.cc:471] SavedModel load for tags { serve }; Status: success: OK. Took 102475 microseconds.
I0000 00:00:1774974673.957853   11000 dump_mlir_util.cc:269] disabling MLIR crash reproducer, set env var `MLIR_CRASH_REPRODUCER_DIRECTORY` to enable.
W0000 00:00:1774974674.072205   11000 flatbuffer_export.cc:4237] TFLite interpreter needs to link Flex delegate in order to run the model since it contains the following Select TFop(s):
Flex ops: FlexTensorListReserve, FlexTensorListSetItem, FlexTensorListStack      
Details:
        tf.TensorListReserve(tensor<2xi32>, tensor<i32>) -> (tensor<!tf_type.variant<tensor<?x64xf32>>>) : {device = ""}
        tf.TensorListSetItem(tensor<!tf_type.variant<tensor<?x64xf32>>>, tensor<i32>, tensor<?x64xf32>) -> (tensor<!tf_type.variant<tensor<?x64xf32>>>) : {device = "", resize_if_index_out_of_bounds = false}
        tf.TensorListStack(tensor<!tf_type.variant<tensor<?x64xf32>>>, tensor<2xi32>) -> (tensor<1x?x64xf32>) : {device = "", num_elements = 1 : i64}
See instructions: https://www.tensorflow.org/lite/guide/ops_select

TFLite model saved → src\edge_gateway\models\model_dynamic.tflite
Kích thước: 38.1 KB
H5 gốc:     264.0 KB
Tỷ lệ:      14.4% so với .h5

Verify src\edge_gateway\models\model_dynamic.tflite...
D:\VKU\iot_safety_system\venv\Lib\site-packages\tensorflow\lite\python\interpreter.py:457: UserWarning:     Warning: tf.lite.Interpreter is deprecated and is scheduled for deletion in
    TF 2.20. Please use the LiteRT interpreter from the ai_edge_litert package.  
    See the [migration guide](https://ai.google.dev/edge/litert/migration)       
    for details.

  warnings.warn(_INTERPRETER_DELETION_WARNING)
INFO: Created TensorFlow Lite XNNPACK delegate for CPU.
Traceback (most recent call last):
  File "D:\VKU\iot_safety_system\tools\training\export_tflite.py", line 198, in <module>
    verify_tflite(args.output)
    ~~~~~~~~~~~~~^^^^^^^^^^^^^
  File "D:\VKU\iot_safety_system\tools\training\export_tflite.py", line 151, in verify_tflite
    interp.allocate_tensors()
    ~~~~~~~~~~~~~~~~~~~~~~~^^
  File "D:\VKU\iot_safety_system\venv\Lib\site-packages\tensorflow\lite\python\interpreter.py", line 554, in allocate_tensors
    return self._interpreter.AllocateTensors()
           ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~^^
RuntimeError: Select TensorFlow op(s), included in the given model, is(are) not supported by this interpreter. Make sure you apply/link the Flex delegate before inference. For the Android, it can be resolved by adding "org.tensorflow:tensorflow-lite-select-tf-ops" dependency. See instructions: https://www.tensorflow.org/lite/guide/ops_selectNode number 0 (FlexTensorListReserve) failed to prepare.