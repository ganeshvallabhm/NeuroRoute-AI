# NeuroRoute AI — Phase 2 Browser Demo Guide

## 1. Access URLs

- **Frontend Playground**: `http://127.0.0.1:5173/`
- **Backend OpenAPI Docs**: `http://127.0.0.1:8000/docs`
- **Backend Health**: `http://127.0.0.1:8000/api/v1/health`

## 2. Step-by-Step Browser Walkthrough

### A. Verify Connectivity Console
1. Open `http://127.0.0.1:5173/`.
2. Confirm **Backend Health Check** shows `OK` and `4 / 4` configured slots.
3. Scroll to **Adaptive Inference Playground (Phase 2)**.

### B. Example Queries & Expected Behavior

1. **Deterministic Arithmetic (Zero LLM Calls)**
   - Click **`Math (No LLM)`** (or enter `Calculate 247 * 36`) and click **Execute Inference**.
   - **Expected**: Answer `8892`, `0 call(s)`, single node `calc_1` (`tool.calculator`, `completed`), confidence `high`.

2. **Simple Factual Query**
   - Click **`Simple Factual`** (`What is the capital of France?`) and select `Speed` or `Balanced`, then click **Execute Inference**.
   - **Expected**: Answer `Paris`, `model.lightweight` node executed, real latency and token count displayed.

3. **Document-Grounded Query**
   - Upload a `.txt` or `.pdf` file using **Upload TXT/PDF Document** (it auto-selects in the document scope list).
   - Ask a question referencing the document and click **Execute Inference**.
   - **Expected**: `retrieve_1` (`tool.tfidf_retriever`) runs before `synth_1`; citations and lexical grounding verification appear.

4. **Compound Document + Arithmetic Query**
   - With a document selected, click **`Compound Doc + Math`** and click **Execute Inference**.
   - **Expected**: `retrieve_1` and `calc_1` appear with empty dependencies (parallel branches), feeding `synth_1` (`model.advanced`) and verification.

5. **Image Query (Vision)**
   - Attach a small PNG or JPEG file under **Optional Image (PNG/JPEG)**, enter `What dominant color is this image?`, and click **Execute Inference**.
   - **Expected**: `vision_1` (`tool.vision_handler`) executes and returns the visual answer with `vision_structural_check`.

6. **Submit Correctness Feedback**
   - After any run, click **Correct** or **Incorrect** at the bottom of the result panel to record feedback for the historical routing optimizer (`/api/v1/routing/policy`).
