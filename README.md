# HarnessLite Community

**Design cable harnesses directly in Autodesk Fusion.**

A community-oriented project for planning and generating editable 3D cable harnesses in mechanical assemblies, without requiring a proprietary connector catalog or production BOM.

> **Project status: pre-release / source separation in progress.**
> This repository currently contains the project scope and release plan only. The distributable Fusion add-in, demonstrations, and automated tests have not yet been published. There is no installable release at this time.

## Why this project exists

Cable routing is often treated as a late-stage mechanical task. A cable that seems to fit in a sketch can still be difficult to assemble when the jacket, individual conductors, endpoint direction, and minimum bend requirements are considered. HarnessLite Community aims to make those constraints visible while designing the assembly, instead of discovering them during fabrication.

The goal is a general-purpose, locally operated Fusion add-in that creates 3D geometry from explicit cable parameters and selected assembly geometry. The community edition is intentionally focused on mechanical cable routing, not enterprise manufacturing data.

## Intended workflow

1. Choose a cable preset or enter custom cable dimensions.
2. Select start and end geometry in a Fusion design.
3. Add or adjust waypoints and endpoint directions.
4. Preview jacket and conductor paths, and review bend and clearance checks.
5. Generate the cable geometry in a test copy of the assembly.
6. Review the result and adjust the route as the assembly changes.

The first public release will demonstrate this workflow with synthetic endpoints and non-proprietary example dimensions. No company CAD or product data is required.

## Feature scope

| Area | Intended capability | Public release status |
| --- | --- | --- |
| Routing | Start/end geometry, waypoints, route preview and editing | Planned |
| 3D geometry | Cable jacket and individual conductor geometry | Planned |
| Endpoint breakout | Adjustable exposed-conductor length and exit direction | Planned |
| Bend checks | Configurable bend limits and clear validation feedback | Planned |
| Wire presets | Generic core count, conductor insulation OD, jacket OD, colors and bend settings | Planned |
| Persistence | Save and re-open a harness in a test Fusion design | Planned |
| Demo | Reproducible synthetic test assembly | Planned |

Feature status above refers only to this independent community edition, not another implementation or private project.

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

There will be no production BOM, ordering information, internal part numbering, company connector or wire libraries, proprietary manufacturing rules, engineering-drawing automation, production pin mappings, company CAD files, credentials, or internal engineering documents. The repository is not intended to exchange or publish production data.

## Installation and compatibility

Not yet available. The first release will document the supported Autodesk Fusion version, operating system, Python dependencies, installation steps, and how to remove the add-in. Runtime operation and dependency licensing will be verified before release.

## Release roadmap

- **0.1 — Core 3D routing:** separate the generic routing and geometry code, establish the public add-in identity, and verify a synthetic cable in Fusion.
- **0.2 — Cable configuration:** provide generic editable presets, improve preview and endpoint editing, and document validation behavior.
- **0.3 — Reliability and contributions:** add repeatable regression cases, installation documentation, a demonstration, issue templates, and release notes.

Versions are proposed milestones, not shipped releases.

## Verification and maintenance

Release candidates should satisfy deterministic geometry tests, an independent check of the source and dependency licenses, a scan for private information, and a native Fusion test using an entirely synthetic assembly. Test evidence, known limitations, and changes will be recorded with the corresponding release.

The goal is to support a maintainable community project through clear issues, focused pull requests, reproducible examples, and transparent release notes. External contributions will be possible after licensing and the initial public release are complete.

## License

Pending ownership, authorization, and third-party dependency review. No source distribution or open-source license is granted by this pre-release document.

Autodesk Fusion is a separate product of Autodesk. HarnessLite Community is an independent project and is not affiliated with or endorsed by Autodesk.

---

### 繁體中文摘要

HarnessLite Community 的目標是在 Autodesk Fusion 內進行通用的 3D 線束規劃與生成，支援可調整的線材幾何、路徑預覽、散線和彎曲檢查。公開版只處理 3D 線束與通用線材預設，不包含公司 BOM、料號、CAD、製造工法、PIN 表或工程圖交付資料。現階段正在準備公開版本，尚無可下載安裝的發行版。
