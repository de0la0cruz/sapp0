"""Register instrumented playback after blind speech recognition on the captured output."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'narration'))
from intake import digest, need, pin, playback, read_json, ref, verify


def pcm_hash(path):
    return subprocess.check_output(['ffmpeg', '-v', 'error', '-nostdin', '-i', str(path), '-map', '0:a:0',
                                    '-ar', '16000', '-ac', '1', '-c:a', 'pcm_f32le',
                                    '-f', 'hash', '-hash', 'sha256', '-'], text=True).strip()


def register(attempt, directory, recognition):
    state = verify(attempt)
    report_file = directory / 'output-comparison.json'
    report = read_json(report_file)
    source = report['source']
    need(source['sha256'] == state['audio_ref']['sha256'], 'WRONG_SOURCE')
    pin(source)
    mixer = pin(report['mixer_output'])
    pin(report['player'])
    need(report['output_matches_source'] is True and report['minimum_correlation'] >= .97, 'OUTPUT_MISMATCH')
    transcript = read_json(recognition)
    asr_input = directory / 'asr-mono.wav'
    need(transcript['schema'] == 'agng-independent-asr-segment-v1'
         and transcript['source_audio_ref'] == ref(asr_input)
         and transcript['initial_prompt'] is None, 'RECOGNITION_SOURCE')
    need(pcm_hash(mixer) == pcm_hash(asr_input), 'RECOGNITION_INPUT_MIXER_MISMATCH')
    stream = json.loads(subprocess.check_output(['ffprobe', '-v', 'error', '-select_streams', 'a:0',
                        '-show_entries', 'stream=duration_ts,sample_rate', '-of', 'json',
                        str(asr_input)]))['streams'][0]
    need(transcript['source_start_sample'] == 0
         and transcript['source_end_sample_exclusive'] == int(stream['duration_ts'])
         and transcript['sample_rate'] == int(stream['sample_rate']), 'FULL_OUTPUT_ASR_REQUIRED')
    need(bool(transcript['transcription']['text'].strip()), 'NO_RECOGNIZED_SPEECH')
    limit = min(report['covered_seconds'], state['duration_seconds'])
    evidence_refs = [ref(directory / 'player.json'), ref(report_file),
                     ref(directory / 'captured-speech.flac'), ref(recognition)]
    observation = directory / 'INSTRUMENTED_OBSERVATION.json'
    fields = dict(schema='sapp0-actual-playback-observation-v1', audio_sha256=source['sha256'],
                  observer='Sapp0 instrumented macOS output and independent offline speech recognition',
                  player='AVAudioPlayerNode on default Studio output with exclusive player mixer capture',
                  played_intervals_seconds=[[0, limit]], observation_method='INSTRUMENTED_OUTPUT_WITH_ASR',
                  output_signal_observed=True, audible_audio_observed=False, evidence_refs=evidence_refs)
    if observation.is_file():
        prior = read_json(observation)
        need({k: v for k, v in prior.items() if k != 'observed_at'} == fields, 'OBSERVATION_CONFLICT')
    else:
        with observation.open('x') as stream:
            json.dump(dict(fields, observed_at=datetime.now(timezone.utc).isoformat()), stream, indent=2)
            stream.write('\n')
    receipt = attempt / ('DERIVED.json' if (attempt / 'DERIVED.json').is_file() else 'IMPORTED.json')
    return playback(receipt, digest(receipt), observation, digest(observation))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('attempt', type=Path)
    parser.add_argument('playback_directory', type=Path)
    parser.add_argument('recognition_report', type=Path)
    args = parser.parse_args()
    print(json.dumps(register(args.attempt.resolve(), args.playback_directory.resolve(),
                              args.recognition_report.resolve())))
