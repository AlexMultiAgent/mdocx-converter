"""Compare the VS Code preset table and template map with the Dify plugin's.

The two plugins keep their style presets in different languages — TypeScript
in ``src/profiles.ts`` and Python in ``src/md2docx.py`` — so nothing can
check them at the same time. This script reads both and reports any drift.

Run it from the repository root:

    cd VSC-plugin-MD2Docx-Converter && npm run compile && cd ..
    python scripts/check-preset-parity.py

It needs the VS Code side built (for ``out/profiles.js`` and
``out/templates.js``) and the Dify side's Python dependencies installed.
"""

import importlib.util
import os
import json
import subprocess
import sys

VSC = 'VSC-plugin-MD2Docx-Converter'
DIFY = 'dify-plugin-MD2Docx'

# --- VS Code side ---
out = subprocess.run(
    ['node', '-e',
     "const p=require('./%s/out/profiles.js');const t=require('./%s/out/templates.js');"
     "console.log(JSON.stringify({presets:p.PROFILE_PRESETS, map:t.BUNDLED_REFERENCE_DOCX, layout:p.TEMPLATE_LAYOUT}))" % (VSC, VSC)],
    capture_output=True, text=True, cwd='.',
)
if out.returncode != 0:
    print(out.stderr)
    sys.exit(1)
vsc = json.loads(out.stdout)
vsc_presets = vsc['presets']
vsc_map = vsc['map']
vsc_layout = vsc['layout']

# --- Dify side ---
spec = importlib.util.spec_from_file_location('md2docx_probe', DIFY + '/src/md2docx.py')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
dify_presets = mod.PROFILE_DEFAULTS
dify_map = mod.TEMPLATE_MAP

problems = []

FONT_MAP = {
    'body': ('body_font', 'body_cjk_font'),
    'heading1': ('heading1_font', 'heading1_cjk_font'),
    'heading2': ('heading2_font', 'heading2_cjk_font'),
    'heading3': ('heading3_font', 'heading3_cjk_font'),
}
SIZE_MAP = {
    'bodySizePt': 'body_size_pt',
    'heading1SizePt': 'heading1_size_pt',
    'heading2SizePt': 'heading2_size_pt',
    'heading3SizePt': 'heading3_size_pt',
}
MARGIN_MAP = {
    'marginTopMm': 'margin_top_mm',
    'marginBottomMm': 'margin_bottom_mm',
    'marginLeftMm': 'margin_left_mm',
    'marginRightMm': 'margin_right_mm',
}
CODE_STYLE_MAP = {
    'font': 'font',
    'sizePt': 'size_pt',
    'lineSpacing': 'line_spacing',
    'shadingFill': 'shading_fill',
}


def effective_line_rule(preset, twips_key, rule_key):
    """The line rule both sides fall back to when the table leaves it out."""
    rule = preset.get(rule_key)
    if rule:
        return rule
    return 'exact' if preset.get(twips_key) is not None else 'auto'


for profile in sorted(set(vsc_presets) | set(dify_presets)):
    v = vsc_presets.get(profile, {})
    d = dify_presets.get(profile, {})
    if profile == 'template':
        if v or d:
            problems.append((profile, 'the template preset should be empty on both sides'))
        continue

    for vkey, (d_ascii, d_cjk) in FONT_MAP.items():
        pair = v.get(vkey)
        if not pair:
            problems.append((profile, f'{vkey} is missing on the VS Code side'))
            continue
        if d.get(d_ascii) != pair['ascii']:
            problems.append((profile, f'{d_ascii}: {d.get(d_ascii)!r} != {pair["ascii"]!r}'))
        if d.get(d_cjk) != pair['eastAsia']:
            problems.append((profile, f'{d_cjk}: {d.get(d_cjk)!r} != {pair["eastAsia"]!r}'))

    for vkey, dkey in SIZE_MAP.items():
        if v.get(vkey) != d.get(dkey):
            problems.append((profile, f'{dkey}: {d.get(dkey)!r} != {v.get(vkey)!r}'))

    for vkey, dkey in MARGIN_MAP.items():
        if v.get(vkey) != d.get(dkey):
            problems.append((profile, f'{dkey}: {d.get(dkey)!r} != {v.get(vkey)!r}'))

    v_twips = v.get('lineSpacingTwips')
    v_mult = v.get('lineSpacing')
    d_twips = d.get('line_spacing_twips')
    d_mult = d.get('line_spacing')
    if v_twips is not None:
        if d_twips != v_twips:
            problems.append((profile, f'line_spacing_twips: {d_twips!r} != {v_twips!r}'))
    elif v_mult is not None:
        if d_mult != v_mult:
            problems.append((profile, f'line_spacing: {d_mult!r} != {v_mult!r}'))

    v_rule = effective_line_rule(v, 'lineSpacingTwips', 'lineSpacingRule')
    d_rule = effective_line_rule(d, 'line_spacing_twips', 'line_spacing_rule')
    if v_rule != d_rule:
        problems.append((profile, f'line spacing rule: {d_rule!r} != {v_rule!r}'))

    # Text colour: every non-template profile forces black, which the Dify
    # side names with a module constant.
    expected_color = getattr(mod, 'NON_TEMPLATE_TEXT_COLOR', None)
    if v.get('color') != expected_color:
        problems.append((profile, f'color: {expected_color!r} != {v.get("color")!r}'))

    # The monospace font is a preset field on the VS Code side and feeds the
    # derived pandoc metadata on the Dify side.
    v_mono = v.get('monoFont')
    d_mono = mod.PROFILE_METADATA.get(profile, {}).get('monofont')
    if v_mono != d_mono:
        problems.append((profile, f'monofont: {d_mono!r} != {v_mono!r}'))

    # The code style of the code blocks: the font, the size, the line spacing
    # and the shading.
    v_code = v.get('codeStyle')
    d_code = d.get('code_style')
    if (v_code is None) != (d_code is None):
        problems.append((profile, f'code style: {d_code!r} != {v_code!r}'))
    elif v_code is not None:
        for vkey, dkey in CODE_STYLE_MAP.items():
            if v_code.get(vkey) != d_code.get(dkey):
                problems.append((
                    profile,
                    f'code style {dkey}: {d_code.get(dkey)!r} != {v_code.get(vkey)!r}'
                ))

# --- template map ---
for profile in sorted(set(vsc_map) | set(dify_map)):
    v = vsc_map.get(profile, {})
    d = dify_map.get(profile, {})
    for language in ('english', 'chinese'):
        # The VS Code side stores a path relative to the extension root, the
        # Dify side a bare file name; compare the file names.
        v_name = v.get(language, '').replace(os.sep, '/').split('/')[-1]
        d_name = d.get(language, '').replace(os.sep, '/').split('/')[-1]
        if v_name != d_name:
            problems.append((profile, f'template for {language}: {d_name!r} != {v_name!r}'))

# --- template layout ---
# The Dify side has no layout table: the templates are generated from the VS
# Code one and copied over byte for byte (scripts/sync-templates.sh). Check
# that the layout table still covers every profile the generator needs.
REQUIRED_LAYOUT_KEYS = (
    'justification', 'indentTwips', 'headingAlign',
    'headingBeforeTwips', 'headingAfterTwips',
    'pageNumberFont', 'pageNumberSizePt',
)
for profile in sorted(vsc_presets):
    layout = vsc_layout.get(profile)
    if profile == 'template':
        if layout:
            problems.append((profile, 'TEMPLATE_LAYOUT should not define the template profile'))
        continue
    if not layout:
        problems.append((profile, 'TEMPLATE_LAYOUT is missing on the VS Code side'))
        continue
    for key in REQUIRED_LAYOUT_KEYS:
        if key not in layout:
            problems.append((profile, f'TEMPLATE_LAYOUT is missing {key}'))
for profile in sorted(set(vsc_layout) - set(vsc_presets)):
    problems.append((profile, 'TEMPLATE_LAYOUT defines a profile that has no preset'))

print('profiles compared:', sorted(set(vsc_presets) | set(dify_presets)))
print('template maps compared:', sorted(set(vsc_map) | set(dify_map)))
if problems:
    print(f'\n{len(problems)} MISMATCH(ES):')
    for profile, what in problems:
        print(f'  {profile}: {what}')
    sys.exit(1)
print('\nEvery font, size, margin, line-spacing value, colour, monospace font, code style and template file matches on both sides.')
print('The VS Code template layout covers every profile.')
