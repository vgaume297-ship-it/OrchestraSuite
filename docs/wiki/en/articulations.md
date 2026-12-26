# Articulations

## Prepare the score

Open a type 0 or 1 MIDI file. Merge fragments only when tracks with the same name belong to one part. Import a list of articulation names from your library if you want to match its spelling. Use **Check names only** when the tracks already have articulation names.

## Sort notes

Review the proposed tracks. Duration, gaps, overlaps, velocity and repeated pitches determine the initial classification. The musical role narrows the available articulations. Automatic roles use two-second windows. Choose a role on a row to override it.

The preview runs locally. Percussion and already articulated tracks normally stay unchanged. Forcing a second sort can undo hand-edited assignments. Inspect low-confidence notes, divisi passages and short attacks in your DAW.

## Optional AI

A profile request sends track features, relevant instrument names, available articulations and your instructions. Check the suggested roles and thresholds before applying one. The separate **AI phrasing curves** option sends phrase descriptions when you apply sorting. The preview can therefore differ from the final file. If a curve is unavailable, the tool reports the number of phrases completed by the model.

Choose **Apply sorting** to update the working copy. Download the MIDI or open it in [Humanizer](humanizer.md). Restoring the original undoes merges and sorting.
