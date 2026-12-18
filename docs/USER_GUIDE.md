# NetraGraph — Step-by-Step User Guide

> **Note:** All demo accounts and sample files in this repository use synthetic data for demonstration and testing purposes only.

---

## 1. How to Start the Application

1. **Start Docker Desktop** on your computer and wait until it shows **Running**.
2. Open a terminal in the `netragraph` folder and start all services:
   ```powershell
   docker compose up -d
   ```
3. Open NetraGraph using either:
   - **Web Browser:** http://localhost:8080
   - **Windows Desktop App:** `desktop/dist/win-unpacked/NetraGraph.exe`

*(Tip: If you ever update the app and see an old screen, press **`Ctrl+Shift+R`** — or click **View → Force Reload** in the Desktop app.)*

---

## 2. Signing In (Which Account to Use)

NetraGraph separates **System Administration** from **Case Investigation**:

| Role | Officer ID | Password | Branch Code | What They Can Do |
| :--- | :--- | :--- | :--- | :--- |
| **Investigating Officer** | `DEMO_IO` | `DemoPass@2026!` | Leave blank *(or `DEMO-BR1`)* | Create cases, upload evidence/ZIPs, review people, run analysis, view Graph/Timeline/Finance/Insights/Summary, use Assistant |
| **Crime Analyst** | `DEMO_ANALYST` | `DemoPass@2026!` | Leave blank *(or `DEMO-BR1`)* | Review duplicates, analyse graphs/patterns, view Alerts & Trends, generate summaries |
| **Station Operator** | `DEMO_OP` | `DemoPass@2026!` | Leave blank *(or `DEMO-BR1`)* | Bulk-import people (`persons.csv`), identifiers, CDRs, and transactions |
| **Administrator** | `ADMIN001` | *(your admin password)* | Leave blank | Manage **Users**, **Organisation** units, **Configuration**, **Permissions**, **Dashboards layout**, **Audit log**, and **System health** *(cannot view case evidence)* |

> **Important:** `DEMO_IO`, `DEMO_ANALYST`, and `DEMO_OP` use an **underscore (`_`)**, not a hyphen (`-`).

---

## 3. Step-by-Step: Investigating a Case (Main Workflow)

Sign in as **`DEMO_IO`** (`DemoPass@2026!`):

### Step 1: Create a Case
1. Click **Cases** in the left sidebar.
2. Click **New case**.
3. Enter a **Title** (e.g. `Karnataka Case`), choose a category, and click **Create**.
4. You will be taken straight to the new case's **Evidence** tab.

### Step 2: Upload Evidence (Single Files, Multiple Files, or `.zip`)
1. On the **Evidence** tab, select the **Document kind** (`Complaint`, `Statement`, `Call records`, `Bank statement`, `UPI statement`, `Image`, or `Other`).
2. Drag and drop **one or more files** — or a **`.zip` archive** containing `.pdf`, `.docx`, `.txt`, `.csv`, `.xlsx`, `.json`, `.jpg`, `.jpeg`, or `.png` files (for example `devtools/fixtures/generated/karnataka_demo_evidence.zip`).
3. Click **Upload**.
4. Wait a few seconds until each file's **STATUS** changes to green **`done`**.

### Step 3: Review Extracted People
1. If a yellow banner appears (**`X people need review`**), click **`Review unresolved`**.
2. For each real person (e.g. `Ramesh Verma`, `Suresh Naik`, `Kiran Shetty`), click **`New person`** (or link to a suggested match).
3. For non-person headings/labels (e.g. `STATEMENT`, `Suspect Contact`), click **`Ignore`**.
4. Click **`Hide review panel`** when finished.

### Step 4: Run Analysis
- Click **`Re-run analysis`** in the top-right header of the case so NetraGraph computes attention scores, communities, link predictions, and financial fraud patterns.

### Step 5: Explore the Intelligence Tabs
Scroll to the top of the case page to switch between tabs:
- **Graph:** Interactive network of people, phones, bank accounts, and vehicles.
  - **Legend colours:** **Red** = Suspect / High-risk person, **Green** = Person / Witness, **Blue** = Phone, **Amber** = Bank account, **Purple** = Vehicle.
  - **Link labels:** Shows `called`, `money (Rs ...)`, `owns`, and dashed blue lines for **Predicted** links.
  - Click any node to open its **Dossier** on the right, or click **`List`** (top-right of the graph toolbar) for a table view.
- **Timeline:** Chronological view of uploaded documents, phone calls, and money transfers.
- **Finance:** Money flow trail across bank/UPI accounts and flagged patterns (structuring, pass-through, circular transfers).
- **Insights:** Ranked key entities by attention score, detected communities, predicted links (**Accept** / **Dismiss**), and flagged patterns.
- **Tasks:** Assign tasks (`To Do → In Progress → Testing → Completed`) to team members who already have access to the case. Assignees update progress under **My tasks** on their Dashboard or in the case **Tasks** tab; the Investigating Officer approves completion (`Testing → Completed`).
- **Summary:** Click **Generate summary** for a plain-English case brief and **Export PDF** to download a report.

### Step 6: Mark Suspects (Turn Nodes Red on the Graph)
1. Click **People** in the left sidebar.
2. Open any person record and change their status from `recorded` to **`suspect`** or **`accused`**.
3. Return to the case **Graph** tab — that person now appears in **Red**.

---

## 4. Other Features in the Left Sidebar

- **Dashboard:** Role-specific KPIs, recent cases, and flagged patterns.
- **People (Registry):** Search all people, phones, bank accounts, and vehicles across cases; review potential duplicates.
- **Alerts & Access requests:** Automatic alerts when an entity in your case also appears in another branch's case (without leaking private case details), plus time-limited cross-branch access approvals.
- **Trends & map:** Category trends and geographic hotspots.
- **Assistant:** Ask natural-language questions about your case data.
- **Import (Data → Import):** Bulk-import structured single tables:
  - As `DEMO_OP` / `DEMO_IO`: `persons`, `identifiers`, `person_relations`, `call_records`, `transactions`.
  - As `ADMIN001`: `org_units` (e.g. `devtools/fixtures/generated/police_org_hierarchy.csv`) and `users` (e.g. `devtools/fixtures/generated/import_users.csv`).

---

## 5. Stopping the Application

When you are done, you can stop the containers without losing your saved data:
```powershell
docker compose stop
```
*(Avoid `docker compose down -v` unless you want to wipe the database volumes.)*
