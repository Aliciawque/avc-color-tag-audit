# AVC Color Tag Audit

Check an H.264 MP4 delivery's color labels in both places, instead of
trusting a single probe of the MP4. Compare the actual sample entry's
`colr/nclx` primaries, transfer, matrix, and full-range bit with an approved
profile. Independently remux the same AVC bitstream (no encoding), then
probe the elementary stream without the MP4 label.

    python3 avc_color_tag_audit.py shot.mp4 --profile bt709 --range limited
    python3 -B -m unittest discover -s tests -v

Python 3.10+, FFmpeg and ffprobe on PATH; tests also require libx264 for generated
clips. Local files only, no input writes, network access or additional Python
packages. Scope one video track and one avc1/avc3 sample description in a
32 MiB or smaller MP4. Select `bt709`, `bt2020-pq` or `bt2020-hlg` and
explicitly choose `full` or `limited`. A missing nclx fails the policy.
Exit 0 means both views match; 1 means a tag failure; 2 means invalid,
unsupported or unprobeable input. The JSON report gives per-layer values.

Tests encode short pattern clips, then deliberately swap only container color
values to show the two views can disagree. The raw-stream result is ffprobe's
stream-level interpretation, not a scan of every SPS or frame. This does not
measure actual pixel color, verify HDR10 mastering metadata or bit depth,
validate full standards compliance, infer a color workflow, or predict player
rendering. A perfectly tagged clip can still be graded or displayed incorrectly.

References: [MP4 RA color types](https://mp4ra.org/registered-types/color-types),
[FFmpeg h264_mp4toannexb](https://ffmpeg.org/ffmpeg-bitstream-filters.html#h264_005fmp4toannexb).
