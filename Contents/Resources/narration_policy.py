"""Prospective owner policy; reading historical media never invokes generation."""
import json
from pathlib import Path

POLICY_PATH = Path(__file__).resolve().parent / 'governance/narration-policy.v1.json'


class NarrationPolicyError(RuntimeError):
    pass


def load_policy(path=None):
    """Read and validate the current policy; missing or altered policy fails closed."""
    try:
        data = json.loads(Path(path or POLICY_PATH).read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise NarrationPolicyError('Narration policy unavailable; generation is held.') from exc
    required = {
        'schema': 'sapp0-narration-policy-v1', 'version': 1,
        'provider': 'elevenlabs', 'route': 'chrome_ui', 'required_plan': 'Creator',
        'silent_fallback': False, 'legacy_generation_allowed': False,
        'credentials_persisted': False, 'automatic_purchase_or_overage': False,
        'existing_media_preserved': True, 'existing_scheduled_jobs_preserved': True,
    }
    if not isinstance(data, dict) or any(type(data.get(k)) is not type(v) or data.get(k) != v for k, v in required.items()):
        raise NarrationPolicyError('Narration policy is invalid; generation is held.')
    if data.get('languages') != ['en', 'fr'] or data.get('genders') != ['female', 'male']:
        raise NarrationPolicyError('Narration assignments require the current owner policy.')
    return data


def require_generation_provider(provider, route):
    """Provider/route gate only; this does not grant account, quota or payment approval."""
    policy = load_policy()
    if (provider, route) != (policy['provider'], policy['route']):
        raise NarrationPolicyError(
            'New narration requires ElevenLabs Creator through the owner-designated Chrome operator. '
            'Legacy generation is disabled; existing media and scheduled posts are preserved.')
    return policy


if __name__ == '__main__':
    print(json.dumps(load_policy(), ensure_ascii=False, indent=2))
