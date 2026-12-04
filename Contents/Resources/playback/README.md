# Verify narration playback on macOS

Sapp0 plays a single file through the default audio output. It captures only this
player's output bus. The microphone and other applications are outside the capture.
Keep the original ElevenLabs download in its episode intake.

1. Run the player with Swift and a new directory for the results.

   ```sh
   swift observe_output.swift "$audio_file" "$new_playback_directory"
   ```

2. Use Python with NumPy, SciPy and FFmpeg to compare the recorded output with
   the exact source. This command writes four-second correlation measurements,
   a compact capture for the receipt, and a mono WAV for speech recognition.

   ```sh
   python3 compare_output.py "$audio_file" "$new_playback_directory"
   ```

3. Run the project's offline recognizer on `asr-mono.wav` without a prompt.
   Supply the resulting `agng-independent-asr-segment-v1` full-file report to
   the intake. The report must identify the same WAV by size and SHA-256.

   ```sh
   python3 register_asr.py "$episode_attempt" "$new_playback_directory" "$full_asr_json"
   ```

The receipt labels the result as instrumented playback. A separate reviewer
checks script correspondence, attribution, captions and any edits before the
episode can enter the verified video collection.
