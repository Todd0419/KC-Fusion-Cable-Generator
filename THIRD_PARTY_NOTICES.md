# Third-party dependencies

This package does not redistribute binary dependencies. It installs a separate Python 3.12 virtual environment from package index wheels. The direct dependency versions match the geometry runtime used for the demonstrated candidate.

| Dependency | Version | Installed metadata / notice |
|---|---|---|
| NumPy | 2.4.6 | BSD-3-Clause and bundled third-party notices; refer to installed wheel licenses |
| cadquery-ocp | 7.8.1.1.post1 | Wrapper wheel contains Apache License 2.0; upstream Open CASCADE and bundled components have their own applicable terms |
| VTK | 9.3.1 | BSD-family notice in installed wheel |

Python and Autodesk Fusion are separate products; neither is redistributed here. Fusion Python API is provided by Autodesk. The dependency installation also resolves their transitive dependencies, whose notices remain in the installed wheel metadata. Review their full upstream terms before any redistribution. Project source is covered by the MIT License; dependency licenses remain separate.
