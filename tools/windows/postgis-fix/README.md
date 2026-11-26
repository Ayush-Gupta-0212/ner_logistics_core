# PostGIS 3.7.0 bundle fix (Windows)

**Symptom:** after installing the PostGIS 3.7.0 bundle for PostgreSQL 17, `CREATE EXTENSION postgis` (or
`scripts\create-database.cmd`) fails with:

```
could not load library "C:/Program Files/PostgreSQL/17/lib/postgis-3.dll": The specified module could not be found.
```

**Cause:** the bundle replaces PostgreSQL's `libcurl.dll` with its own MinGW build (curl 8.20.0), which needs
`libbrotlidec.dll` and `libnghttp2-14.dll`. The bundle doesn't include them. PostGIS loads PROJ, which loads
libcurl, so PostGIS fails to load.

**Fix:** copy the three DLLs in this folder into `C:\Program Files\PostgreSQL\17\bin`. Double-click `install.cmd`
and click **Yes** on the admin prompt. It only adds files that are missing.

| File | Source | License |
|---|---|---|
| `libbrotlicommon.dll`, `libbrotlidec.dll` | MSYS2 package `mingw-w64-x86_64-brotli-1.2.1-1` | MIT |
| `libnghttp2-14.dll` | MSYS2 package `mingw-w64-x86_64-nghttp2-1.71.0-1` | MIT |

They come from the `mingw64` repository (https://repo.msys2.org/mingw/mingw64/), which uses the same `msvcrt`
runtime as the bundle's libcurl. Verified 2026-11-26: with them in place, `postgis-3.dll` resolves all 51
dependencies, and PostGIS 3.7.0 + pgRouting 4.0.1 load.
