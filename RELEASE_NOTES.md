# KC-Fusion Cable Generator v0.1.1-rc.2

License-only update of the first public pre-release, authorized by the project owner on 2026-12-27. The application code and tests are unchanged.

- Original interactive 3D routing UI: endpoint selection, waypoints and dragging, A/B breakout editing, previews, smoothing and jacket/conductor generation.
- Independent installation: Windows 64-bit, Python 3.12; one-time pinned dependency setup and self-contained offline tests.
- Removed enterprise BOM/production metadata, proprietary catalogs, CAD files and original product Git history.
- Validation: owner demonstrated the workflow in Fusion; portable independent runtime installed successfully, 13/13 offline regressions and two synthetic board-to-board geometry cases passed. Final portable package native loading remains deferred.
- Known limitations: finite supported reference endpoint geometry classes; generalized connector database, connector-free design and engineering drawings are future milestones.
- Project source is released under the MIT License. Preserve the license notice when redistributing code. Dependencies are installed separately under their own licenses.
