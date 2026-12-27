# KC-Fusion Cable Generator

**English** | [繁體中文](README.zh-TW.md)

**Design cable harnesses directly in Autodesk Fusion.**

A community-oriented project for planning and generating editable 3D cable harnesses in mechanical assemblies, without requiring a proprietary connector catalog or production BOM.

> **Project status: v0.1.1-rc.1 public pre-release.**
> The independent v0.1.1 candidate was tested by the project owner in Autodesk Fusion. Source and a standalone installation package are now available. [Download the pre-release ZIP](https://github.com/Todd0419/KC-Fusion-Cable-Generator/releases/tag/v0.1.1-rc.1) or read the [installation guide](INSTALL.md). Source license selection remains pending.

## Why this project exists

Cable routing is often treated as a late-stage mechanical task. A cable that seems to fit in a sketch can still be difficult to assemble when the jacket, individual conductors, endpoint direction, and minimum bend requirements are considered. KC-Fusion Cable Generator aims to make those constraints visible while designing the assembly, instead of discovering them during fabrication.

The goal is a general-purpose, locally operated Fusion add-in that creates 3D geometry from explicit cable parameters and selected assembly geometry. The community edition is intentionally focused on mechanical cable routing, not enterprise manufacturing data.

## Development milestone: board-to-board 3D routing

The independent local candidate preserves the original routing interface and workflow. The board-to-board demonstration was completed in Fusion on December 27, 2026. This is evidence of a successful workflow, not a claim that all native regression cases are complete.

- **Connector selection:** select supported PCBA-mounted connectors at A and B, establish endpoint positions and orientation, and configure cable properties.
- **Interactive route editing:** draw the route, drag endpoint control arrows, insert or move intermediate control points, adjust lead-out direction and first-bend geometry, and optionally specify waypoints by coordinates or selected reference geometry.
- **Preview and smoothing:** preview the original route, compare a smoothed candidate, accept or cancel the candidate, and save or reopen route drafts. The solver checks conductor/jacket bend and clearance limits; a failed smoothing attempt does not authorize lowering those limits.
- **Endpoint breakout:** independently adjust A/B breakout length and local bends, preview and apply changes. Preserve the original geometry until an edit is accepted.
- **Cable generation:** choose the wire preset or configurable dimensions, review the full route, set the desired breakout lengths, and generate 3D jacket and conductor geometry. Existing route editing and preview support further adjustment.

## Demonstration: from endpoint setup to finished 3D harness

### 1. Select the two connectors and set breakout lengths

The preview identifies both ends and displays adjustable lead-out lengths. The example shows approximately 24 mm at each end.

<img src="docs/images/01-endpoint-selection.png" alt="Fusion endpoint selection with 24 mm breakout preview at each end" width="820">

### 2. Edit the route interactively

The centerline, individual conductor paths and control arrows allow the route and endpoint bends to be adjusted before geometry is created.

<img src="docs/images/02-interactive-routing.png" alt="Interactive cable centerline and colored exposed-conductor route preview with control arrows" width="820">

### 3. Generate the 3D harness

The result shows a curved outer jacket and six individually colored exposed conductors connected to both ends of the example assembly.

<img src="docs/images/03-generated-harness.png" alt="Generated 3D cable jacket and six exposed colored conductors between two boards" width="820">

*Actual Fusion screenshots supplied by the project owner; local candidate v0.1.1, December 27, 2026. Demonstration only, not manufacturing qualification.*

## Intended workflow

1. Choose a cable preset or enter custom cable dimensions.
2. Select start and end geometry in a Fusion design.
3. Add or adjust waypoints and endpoint directions.
4. Preview jacket and conductor paths, and review bend and clearance checks.
5. Generate the cable geometry in a test copy of the assembly.
6. Review the result and adjust the route as the assembly changes.

The initial pre-release demonstrates this workflow with generic endpoint reference geometry and example dimensions. No company CAD or product data is required.

## Feature scope

| Area | Intended capability | Public release status |
| --- | --- | --- |
| Routing | Start/end geometry, waypoints, route preview and editing | Local candidate demonstrated |
| 3D geometry | Cable jacket and individual conductor geometry | Local candidate demonstrated |
| Endpoint breakout | Adjustable exposed-conductor length and exit direction | Local candidate demonstrated |
| Bend checks | Configurable bend limits and clear validation feedback | Local candidate demonstrated |
| Wire presets | Generic core count, conductor insulation OD, jacket OD, colors and bend settings | Local candidate demonstrated |
| Persistence | Save and re-open a harness in a test Fusion design | Planned |
| Demo | Reproducible synthetic test assembly | Planned |

The first five items are implemented in the candidate; full native regression, persistence and broader synthetic fixtures remain under verification.

## Cable presets

A preset is a starting point for design, not a manufacturing certificate. The first release will support editable quantities and dimensions in millimetres, including:

- insulated conductor outer diameter and jacket outer diameter;
- number of conductors and optional pairing;
- jacket and conductor display colors;
- user-selected minimum jacket and conductor bend radii;
- start/end breakout lengths.

Generic sample presets will be explicitly marked as illustrative. Manufacturer-specific presets, if added, must cite an authorized public datasheet and must not contain internal measurements, proprietary test results, or confidential part data. Users must validate dimensions and minimum bend limits against their actual cable.

## Planned architecture

```text
Fusion command and preview
           |
           v
Generic cable configuration + selected geometry
           |
           v
Route planning / bend and clearance checks
           |
           v
Fusion 3D model generation
```

Geometry logic and Fusion integration will be separated where practical so calculations can be tested independently from the desktop application. The public edition will use its own add-in identity and Git history.

## What is deliberately excluded

There will be no production BOM, ordering information, internal part numbering, company connector or wire libraries, proprietary manufacturing rules, company-specific drawing automation, production pin mappings, company CAD files, credentials, or internal engineering documents. The repository is not intended to exchange or publish production data.

## Quick start

> The pre-release package is available. Follow [INSTALL.md](INSTALL.md), including the one-time independent dependency setup.

### 1. Install in Autodesk Fusion (Windows)

1. Download the v0.1.1-rc.1 ZIP from the repository's [Releases](https://github.com/Todd0419/KC-Fusion-Cable-Generator/releases/tag/v0.1.1-rc.1) page and follow the [installation guide](INSTALL.md). Run the one-time dependency setup before registering the add-in.
2. Extract all files to a permanent folder. Do not run the add-in from inside a ZIP and do not move individual files out of its folder.
3. Confirm that the add-in folder contains the Python entry file and matching `.manifest` file. The folder and both filenames must share the same base name.
4. Open Autodesk Fusion and switch to the Design workspace.
5. Choose **Utilities → Add-Ins → Scripts and Add-Ins**; select the Add-Ins tab.
6. Use the plus button to register the extracted add-in folder, then select the new add-in and click Run.
7. Enable the startup option only after confirming that the add-in starts and stops normally.

Alternatively, a manual installation can place the complete add-in folder under `%APPDATA%\Autodesk\Autodesk Fusion 360\API\AddIns`. Restart Fusion to reload the add-in list. Keep the original folder intact.

See Autodesk's [add-in management guide](https://help.autodesk.com/cloudhelp/ENU/Fusion-Model/files/SLD-MANAGE-SCRIPTS-ADD-INS.htm) and [manual installation instructions](https://help.autodesk.com/view/fusion360/ENU/?caas=caas%2Fsfdcarticles%2Fsfdcarticles%2FHow-to-install-an-ADD-IN-and-Script-in-Fusion-360.html).

### 2. Generate your first harness

- Create a test design with two simple endpoint reference geometries. Save a copy before generating geometry.
- Open the cable generator command in the Design workspace after the add-in is running.
- Select the two endpoints, choose a generic wire preset, and confirm units (mm), jacket OD, insulated conductor OD and core count.
- Choose the exit directions and insert waypoints in the order the cable should pass through.
- Preview the route, inspect bend and clearance feedback, adjust endpoint breakout lengths and waypoints if needed, then generate the 3D geometry.
- Inspect the resulting assembly and save or undo the generated geometry as appropriate. Never treat a visual preview as proof of physical manufacturability.

Command labels and actual workflow screenshots are documented above; exact supported Fusion versions require further native compatibility validation.

### 3. Update or uninstall

Stop the add-in in the Scripts and Add-Ins dialog before replacing it. Back up your design, replace only the community add-in folder with the new release files, restart Fusion and test a sample. To uninstall, stop the add-in and remove only the registered community add-in folder; do not remove project designs or other add-ins.

### 4. Troubleshooting

- **Add-in not listed:** check the folder name, entry file and manifest, and try registering the folder again.
- **Run fails:** check the release's supported OS, Fusion version and documented dependencies.
- **No generation or impossible route:** select a valid endpoint, check dimensions and waypoint order, and revise the route rather than bypassing bend checks.
- **Reporting a problem:** include Fusion version, public release version, error text, reproduction steps and a synthetic sample. Never attach proprietary models or company data.

### 使用者快速入門（繁體中文）

下載預發行 ZIP 完整解壓縮，先執行一次依賴安裝腳本，再於 Fusion 的 Design 工作區開啟「Utilities → Add-Ins → Scripts and Add-Ins」，切換 Add-Ins 分頁，按加號加入外掛資料夾，再按 Run。選取兩端位置、選擇線材預設、設定出線方向和必經點，預覽確認後生成 3D 線束。第一次操作請使用空白測試設計，更新前先停止外掛並備份設計。

## Release roadmap

- **Milestone 1 — Board-to-board 3D routing:** implemented in the independent local candidate; endpoint setup, interactive editing and 3D generation demonstrated in Fusion. Complete release and authorization review before public source distribution.
- **Milestone 2 — Connector database:** create a generic, openly documented connector registry using redistributable public data or user-provided local models. Select connector type, orientation, and terminal geometry without relying on an internal library.
- **Milestone 3 — Harness-first design:** create a standalone cable from a form, choosing A/B connectors or generic endpoints, cable type, wire count, length, breakout and routing parameters without first selecting connectors on a PCBA.
- **Milestone 4 — Engineering drawing:** generate a generic 2D drawing from the saved 3D harness with an associative Fusion view where supported, dimension references, optional pin tables and PDF export. Validate actual native Drawing behavior before promising automation. Company templates and manufacturing metadata remain excluded.

The roadmap describes future milestones; the initial 3D routing pre-release is available.

## Verification and maintenance

Release candidates should satisfy deterministic geometry tests, an independent check of the source and dependency licenses, a scan for private information, and a native Fusion test using an entirely synthetic assembly. Test evidence, known limitations, and changes will be recorded with the corresponding release.

The goal is to support a maintainable community project through clear issues, focused pull requests, reproducible examples, and transparent release notes. External contributions will be possible after licensing and the initial public release are complete.

## License

Source publication authorized by the project owner. The source is publicly visible; an open-source license has not yet been selected. No additional reuse or redistribution permissions are granted. See [third-party notices](THIRD_PARTY_NOTICES.md).

Autodesk Fusion is a separate product of Autodesk. KC-Fusion Cable Generator is an independent project and is not affiliated with or endorsed by Autodesk.

---

### 繁體中文摘要

KC-Fusion Cable Generator 的目標是在 Autodesk Fusion 內進行通用的 3D 線束規劃與生成，支援可調整的線材幾何、路徑預覽、散線和彎曲檢查。公開版只處理 3D 線束與通用線材預設，不包含公司 BOM、料號、CAD、製造工法、公司專用 PIN 表或工程圖交付資料。已提供 v0.1.1-rc.1 預發行安裝包與原始碼。
