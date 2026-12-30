# Source checksum maintenance

The checksum inventory describes the tracked files in this skill directory. To
verify the currently checked-out candidate, run from this directory:

```sh
sha256sum -c SHA256SUMS.txt
```

The previous digest list is preserved byte-for-byte in
[historical-source-manifest-before-2026-12-31.txt](historical-source-manifest-before-2026-12-31.txt).
An independent check of commit `58cafb3fea61b5acc1a11c71fa537c61ed40da0d`
found 45 recorded digests that did not match the checkout, including 42 that
matched when a terminal newline was added. The remaining three files had
subsequent changes.

This refresh records actual tracked bytes, not an assertion that the old
artifact matched this checkout or that host integrations have been validated.
