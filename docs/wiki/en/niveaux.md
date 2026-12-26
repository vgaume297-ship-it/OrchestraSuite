# Levels

## Choose a target

Add one audio file per track. Pick a reference track, the batch median or a fixed integrated loudness in LUFS. A sustained articulation is a useful reference. Clips shorter than 400 ms use an ungated measurement.

## Balance and peak protection

Use loudness matching alone for articulations of one instrument. For a full orchestra, review instrument matches before applying orchestral weights. Unknown instruments keep neutral gain. The balance contribution in dB is `λ × 10 × log10(weight)`. Adjust documented and estimated weights separately.

The true peak ceiling includes skipped attacks. If a track would exceed the ceiling, the engine first lowers the shared target up to the configured maximum, then limits individual gains. The graph compares measured and corrected levels.

## Export

Switch between Before and After at the same playback position. Mute excludes a track from the tutti but keeps its file. Download the calibrated ZIP or copy gains to your original tracks in Logic. Avoid applying gains twice. Continue to [Reverb](reverberation.md).
