# Settings and AI

## Language and session

Choose **English** or **Français** in the navigation. This browser remembers the choice. Switching reloads the interface, so download results and save edits first. Decimal formatting, theme and OCR languages are separate settings.

The new session launcher option clears working files at startup. It keeps preferences, the stage and the target library. Tabs connected to the same local server share a session.

## OpenRouter and Mistral 5 Nano

Select OpenRouter and enter a key. The server verifies it and stores it in a private, unencrypted file outside the project. Test connection checks access without generating text. Sending a test prompt, requesting profiles or generating AI curves can incur charges. The selected model is `mistralai/mistral-5-nano`.

Your prompts and extracted musical features, including track names or phrase details where needed, go to the provider. Use local rules or configure Ollama for local processing. The token budget covers reasoning and the answer. A truncated answer is rejected. Increase the budget or shorten the request before retrying.

[Humanizer](humanizer.md) and [Articulations](articulations.md) validate proposed settings before use. Check whether each result came from AI or local rules. The AI assistant is independent of audio analysis and PDF recognition.

## Diagnostics

Use Tests for the local test suite. Logs show operations and errors. Review any exported logs for private names and paths before sharing. The [HTTP reference](api.md) lists local operations.
