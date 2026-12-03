from llama_cpp import Llama
import time

model_path = "Models/Doctored/gemma-4-E2B_q4_0-it_Doctored.gguf"
print(f"Loading model: {model_path}")
start = time.time()
try:
    llm = Llama(model_path=model_path, n_ctx=2048)
    print(f"Model loaded in {time.time() - start:.2f}s")
    print("Generating response...")
    res = llm.generate("Hello", max_tokens=10)
    print(f"Response: {res}")
except Exception as e:
    print(f"Error loading model: {e}")
