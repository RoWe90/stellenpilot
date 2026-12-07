# RoWe90 release channel

Run the offline suite, Playwright and image checks in the fork. Protect the GitHub
`production` environment with required reviewers. Build the candidate from the
exact reviewed commit on main. A tag such as `v1.0.0-rw.1-rc.1` triggers the
candidate workflow. It publishes only the tested linux/amd64 image under the
candidate tag. Never use a backup tag to publish.

Test the candidate by digest in isolated [Unraid staging](unraid/MIGRATION.md).
For a published candidate, substitute the digest-pinned GHCR image for the local
build in the standalone staging file and start it with `--no-build` on a verified
copy. Record its revision, digest and acceptance results. The local RC build by
itself is insufficient for approving a registry image.

After acceptance, run **Fork release checks** manually on main with the exact
candidate tag (without the leading v) and the approved sha256 digest. The job
checks the digest and image revision against main before tagging the same image
as `1.0.0-rw.1` and `latest`. Publish the fork's GitHub release with the matching
stable Git tag `v1.0.0-rw.1` and migration notes only after successful promotion.
Python package metadata uses `1.0.0+rw.1`. No upstream package is published.
