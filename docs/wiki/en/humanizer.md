# Humanizer

## Prepare a variation

Load a MIDI file or use the output of [Articulations](articulations.md). Select a playing style. At 50% intensity you hear the profile values. Ensemble cohesion determines how much motion the sections share.

Check family assignments and unusually low notes. These can be keyswitches. Set the low note cutoff to preserve them. Grouping by instrument lets separate articulation tracks share timing and controller changes. Track overrides take priority over family and style settings.

## Dynamics and phrasing

Draw a curve or generate one from the file. Click to add a point, drag to move it and Shift-click to delete. Set curve attraction above zero. Existing CC1 or CC11 data may supply the initial shape. A generated controller can replace an existing lane, so check the overwrite option.

The local method uses melodic shape and density. The AI method sends phrase descriptions up to the configured phrase limit. Later phrases use local rules. Check each curve’s source and the generation summary. Profile suggestions are a separate operation. Applying one replaces style and track settings.

## Compare and export

Press Ctrl Enter or ⌘ Enter. Compare original and processed notes in the piano roll. Preview uses simple synthesis. Check the downloaded MIDI in your sample library. To reproduce a variation keep the source, seed, settings and curves together and use the same engine version. Regenerating AI curves can change the result.
