# KC-Fusion Cable Generator v0.1.1

[繁體中文](INSTALL.zh-TW.md)

Independent community **release candidate**. This package preserves the routing workflow demonstrated by the project owner in Autodesk Fusion on 2026-12-27. No enterprise manufacturing BOM, internal part database, CAD reference files or production drawing automation are included.

## Install (Windows 64-bit)

1. Extract the complete ZIP to a permanent folder. Keep the folder structure.
2. Install 64-bit Python 3.12 from https://www.python.org/downloads/ if it is not already installed.
3. Run 01_Setup_Dependencies.cmd once. It creates a separate local Python runtime in KCCableGeneratorFull/.runtime and installs pinned dependencies. It does not modify your existing Fusion add-ins or require a model/API key. Internet access is needed for the first dependency install.
4. Optional: run 02_Test_Offline.cmd to verify the independent geometry runtime.
5. In Fusion Design, open Utilities > Add-ins > Scripts and Add-ins, choose Add-ins, and add the KCCableGeneratorFull directory (the folder containing the matching manifest and Python entry file). Stop any older registration of this same candidate first. Select and Run; leave startup disabled until verified.
6. In the Solid Modify panel, open the original routing command (線束走線 [0.1.1]). Select supported reference connector geometry at both ends; adjust lead-out, loose conductors, the route, preview and smoothing; generate only after geometry checks pass. Use a test assembly or a copy.

The connector recognizer still supports the finite example reference geometry classes used in the demonstrated candidate; arbitrary connector catalog and connector-free design are future work. Pin numbers are geometric examples, not certified electrical pin assignments.

## Verification

The tested UX, geometry algorithms and command placement are unchanged from the owner-verified local v0.1.1 candidate. Packaging replaces the reference to the private project's Python runtime with an independent runtime. Native Fusion loading from this final portable package remains a separate validation step. Offline tests must not be represented as physical manufacturing qualification.

See the actual three-step demonstration at https://github.com/Todd0419/KC-Fusion-Cable-Generator .

## Distribution

This pre-release is published with the owner's authorization. Source is publicly visible; a project source license has not yet been selected, so no additional reuse or redistribution permission is granted. Third-party libraries are installed from their own package source rather than bundled. See THIRD_PARTY_NOTICES.md and RELEASE_NOTES.md.
