# Observe the macOS playback output

Use the macOS playback utility for an approved local audio download. It plays the file through the default system output and records the stream observed in the output mixer at its negotiated sample rate. Run it on the designated playback host when that host's audio device is available.

```sh
R="$HOME/Library/Application Support/Sapp0/Narration Runtime/current"
swift "$R/playback/observe_output.swift" "/absolute/path/to/download.mp3" "/absolute/new/observation-folder"
```

The destination must be new. Keep its output CAF, event JSON and original media together. The output-mixer observation documents playback. Source correspondence and the selected voice still require their independent reviews.
