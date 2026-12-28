import json
import os

from aiassets import manifest as manifest_module

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def build():
    return manifest_module.build_manifest(REPO_ROOT)


def test_manifest_reports_both_products():
    result = build()
    kinds = sorted(product['id'] for product in result['products'])
    assert kinds == ['dify-plugin', 'vscode-extension']


def test_manifest_carries_the_25_settings_and_12_commands():
    result = build()
    vsc = next(p for p in result['products'] if p['id'] == 'vscode-extension')
    assert len(vsc['settings']) == 25
    assert len(vsc['commands']) == 12
    assert vsc['settings'][0]['key'].startswith('mdocxConverter.')


def test_manifest_carries_the_three_dify_tools():
    result = build()
    dify = next(p for p in result['products'] if p['id'] == 'dify-plugin')
    assert [tool['name'] for tool in dify['tools']] == [
        'md_to_docx', 'md_to_docx_advanced', 'mermaid_converter'
    ]


def test_manifest_records_the_six_profiles_with_their_values():
    result = build()
    profiles = {profile['id']: profile for profile in result['profiles']}
    assert sorted(profiles) == ['academic', 'business', 'official', 'technical', 'template', 'thesis']
    academic = profiles['academic']
    assert academic['body_font'] == {'latin': 'Times New Roman', 'east_asia': 'SimSun'}
    assert academic['body_size_pt'] == 12
    assert academic['line_spacing']['multiplier'] == 1.5
    assert academic['margins_mm'] == {'top': 25.4, 'bottom': 25.4, 'left': 31.75, 'right': 31.75}
    assert profiles['official']['line_spacing']['twips'] == 580
    assert profiles['official']['line_spacing']['rule'] == 'exact'


def test_the_template_profile_applies_no_overrides():
    result = build()
    template = next(p for p in result['profiles'] if p['id'] == 'template')
    assert template['applies_overrides'] is False
    assert 'body_font' not in template


def test_manifest_lists_the_ten_templates():
    result = build()
    assert len(result['templates']) == 10
    names = sorted(entry['file'] for entry in result['templates'])
    assert names[0] == 'reference_chinese_academic.docx'
    assert names[-1] == 'reference_english_thesis.docx'


def test_manifest_maps_the_thirteen_style_settings_to_dify_parameters():
    result = build()
    mapping = {entry['vscode_setting']: entry['dify_parameter'] for entry in result['settings_parameter_mapping']}
    assert len(mapping) == 13
    assert mapping['mdocxConverter.bodyFont'] == 'body_font'
    assert mapping['mdocxConverter.heading3SizePt'] == 'heading3_size_pt'
    assert 'mdocxConverter.pandocPath' not in mapping


def test_each_product_keeps_its_own_defaults():
    result = build()
    vsc = next(p for p in result['products'] if p['id'] == 'vscode-extension')
    dify = next(p for p in result['products'] if p['id'] == 'dify-plugin')
    vsc_profile = next(s for s in vsc['settings'] if s['key'] == 'mdocxConverter.styleProfile')
    dify_profile = next(
        t for t in dify['tools'] if t['name'] == 'md_to_docx'
    )
    dify_profile_param = next(
        p for p in dify_profile['parameters'] if p['name'] == 'style_profile'
    )
    assert vsc_profile['default'] == 'template'
    assert dify_profile_param['default'] == 'academic'


def test_manifest_is_serialisable_and_stable():
    first = json.dumps(build(), sort_keys=True, ensure_ascii=False)
    second = json.dumps(build(), sort_keys=True, ensure_ascii=False)
    assert first == second
