Reads the text in a challan photo on the phone itself (Medicine Database, Add from challan). The photo is not sent anywhere.

ort-*.js, ort-*.wasm   onnxruntime-web 1.31.1 (Microsoft, MIT), from npm: ort.wasm.min.js, ort-wasm-simd-threaded.mjs and .wasm
find-v5.onnx           PP-OCRv5_mobile_det (PaddleOCR, Apache 2.0): finds the pieces of text
read-en-v5.onnx        en_PP-OCRv5_mobile_rec (PaddleOCR, Apache 2.0): reads each piece
letters-en-v5.txt      the letters read-en-v5.onnx knows
Models from github.com/PT-Perkasa-Pilar-Utama/ppu-paddle-ocr-models. Phones keep these files for good:
a changed file must get a new name (also in src/lib/challan/challan.worker.js).
