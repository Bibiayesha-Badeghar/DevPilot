# Sample Investigation Walkthrough

This walkthrough uses the included sample repository at `sample_repositories/checkout_service`.

## Scenario

`sample_repositories/checkout_service/src/checkout/calculator.py` applies `apply_percentage_discount` twice sequentially inside `calculate_order_total`, causing `tests/test_calculator.py::test_order_total_with_discount` to fail (`89.1` instead of `99.0`).

## Step-by-Step Workflow

1. **Register the Repository**
   - Open **Repository Explorer** (`http://127.0.0.1:5173`).
   - Enter the absolute path to `sample_repositories/checkout_service` and click **Add Repository**.
   - Inspect detected languages (`Python`, `TOML`, `Markdown`, `Text`), important files (`README.md`, `pyproject.toml`, `requirements.txt`), directory tree, and search `calculate_order_total`.

2. **Submit a Bug Report**
   - Switch to **Investigations**.
   - Select `checkout_service` and submit:
     > `calculate_order_total returns a smaller amount than expected when discount_rate is 0.10. Expected 99.0 for subtotal 100.0 and tax_rate 0.10.`

3. **Inspect Live Timeline & Evidence**
   - Watch the **Evidence Timeline** populate with real operations:
     - `investigation_created`
     - `bug_report_parsed`
     - `tool_call` (`analyze_repository`, `search_code`, `inspect_code`)
     - `execution_path_traced` (Python AST detects `apply_percentage_discount` invoked 2 times in `calculate_order_total`)
     - `hypothesis_generated` (marked `Unverified` with `medium` confidence in deterministic mode)
     - `patch_generated` & `user_approval_requested` (`pending_approval`)

4. **Reproduce Failure Before Patching (Optional Baseline)**
   - Open the **Test Results** tab and click **Run All Discovered Tests**.
   - Observe `1 passed, 1 failed` (`verification_status: failure_reproduced`).

5. **Review, Approve & Verify Patch**
   - Open the **Patch Review** tab to inspect the unified diff removing the duplicate `discounted_again = apply_percentage_discount(...)` call.
   - Click **Approve & Apply Patch** (DevPilot captures a `PatchBackup` snapshot before writing).
   - Return to **Test Results** and click **Run All Discovered Tests**.
   - Observe `2 passed, 0 failed` (`verification_status: verified_fixed`).

6. **Review Report & Optional Rollback**
   - Open **Final Report** to review all 11 sections and export JSON.
   - To restore the sample repository to its original buggy state for another demo, open **Patch Review** and click **Rollback Patch**.
