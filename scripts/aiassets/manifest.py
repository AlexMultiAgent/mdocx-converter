"""Assemble ``ai-manifest.json`` from the product sources.

The manifest is generated, exactly like the reference templates: the product
sources are the truth and this module only reads them.  The parts that need a
human voice come from ``scripts/ai-manifest.curated.json``.
"""

import json
import re

from . import sources

CAMEL_BOUNDARY_RE = re.compile(r'(?<!^)(?=[A-Z])')

LANGUAGES = ('english', 'chinese')


def to_snake(name):
    """`bodyFont` -> `body_font`, `heading1SizePt` -> `heading1_size_pt`."""
    return CAMEL_BOUNDARY_RE.sub('_', name).lower()


def _vscode_settings(package):
    properties = package['contributes']['configuration']['properties']
    settings = []
    for key in sorted(properties):
        spec = properties[key]
        entry = {
            'key': key,
            'type': spec.get('type', 'string'),
            'default': spec.get('default'),
            'description': spec.get('description', ''),
        }
        if 'enum' in spec:
            entry['enum'] = list(spec['enum'])
        settings.append(entry)
    return settings


def _vscode_commands(package):
    commands = []
    for command in package['contributes']['commands']:
        # `package.json` names the identifier `command`, not `id`; the
        # manifest calls it `id` so both products use the same field name.
        commands.append({
            'id': command['command'],
            'title': command['title'],
            'category': command.get('category', ''),
        })
    commands.sort(key=lambda item: item['id'])
    return commands


def _dify_tools(specs):
    tools = []
    for spec in specs:
        parameters = []
        for parameter in spec['parameters']:
            entry = {
                'name': parameter['name'],
                'type': parameter['type'],
                'required': bool(parameter.get('required', False)),
                'form': parameter.get('form', ''),
                'description': (parameter.get('human_description') or {}).get('en_US', ''),
            }
            if 'default' in parameter:
                entry['default'] = parameter['default']
            if 'options' in parameter:
                entry['enum'] = [option['value'] for option in parameter['options']]
            parameters.append(entry)
        tools.append({
            'name': spec['identity']['name'],
            'label': spec['identity']['label']['en_US'],
            'description': spec['description']['human']['en_US'],
            'parameters': parameters,
        })
    tools.sort(key=lambda item: item['name'])
    return tools


def _profiles(presets):
    profiles = []
    for name in sorted(presets):
        preset = presets[name]
        profile = {'id': name, 'applies_overrides': bool(preset)}
        if preset:
            profile['body_font'] = {
                'latin': preset['body']['ascii'],
                'east_asia': preset['body']['eastAsia'],
            }
            profile['body_size_pt'] = preset.get('bodySizePt')
            headings = []
            for level in (1, 2, 3):
                pair = preset.get('heading%d' % level)
                if not pair:
                    continue
                headings.append({
                    'level': level,
                    'font': {'latin': pair['ascii'], 'east_asia': pair['eastAsia']},
                    'size_pt': preset.get('heading%dSizePt' % level),
                })
            profile['headings'] = headings
            profile['margins_mm'] = {
                'top': preset.get('marginTopMm'),
                'bottom': preset.get('marginBottomMm'),
                'left': preset.get('marginLeftMm'),
                'right': preset.get('marginRightMm'),
            }
            profile['line_spacing'] = {
                'multiplier': preset.get('lineSpacing'),
                'twips': preset.get('lineSpacingTwips'),
                'rule': preset.get('lineSpacingRule', 'auto'),
            }
            code = preset.get('codeStyle')
            if code:
                profile['code_style'] = {
                    'font': code['font'],
                    'size_pt': code['sizePt'],
                    'line_spacing': code['lineSpacing'],
                    'shading_fill': code.get('shadingFill'),
                }
        profiles.append(profile)
    return profiles


def _templates(template_map):
    usage = {}
    for profile in sorted(template_map):
        for language in LANGUAGES:
            relative = template_map[profile][language].replace('\\', '/')
            file_name = relative.split('/')[-1]
            entry = usage.setdefault(file_name, {
                'file': file_name,
                'language': 'en' if language == 'english' else 'zh',
                'used_by_profiles': [],
                'vsc_path': '%s/multi-templates/%s' % (sources.VSC_DIR, file_name),
                'dify_path': '%s/multi-templates/%s' % (sources.DIFY_DIR, file_name),
            })
            entry['used_by_profiles'].append(profile)
    return [usage[name] for name in sorted(usage)]


def _style_parameter_names(tools):
    """The thirteen style overrides.

    The Dify plugin has two conversion tools: ``md_to_docx`` with six
    parameters and ``md_to_docx_advanced`` with those six plus thirteen style
    overrides.  The difference between the two is exactly the set of style
    controls, so it is derived rather than typed.
    """
    by_name = {tool['name']: tool for tool in tools}
    basic = by_name.get('md_to_docx')
    advanced = by_name.get('md_to_docx_advanced')
    if basic is None or advanced is None:
        return set()
    basic_names = {parameter['name'] for parameter in basic['parameters']}
    advanced_names = {parameter['name'] for parameter in advanced['parameters']}
    return advanced_names - basic_names


def _settings_parameter_mapping(settings, tools):
    style_names = _style_parameter_names(tools)
    mapping = []
    for setting in settings:
        suffix = setting['key'].split('.', 1)[-1]
        candidate = to_snake(suffix)
        if candidate in style_names:
            mapping.append({
                'vscode_setting': setting['key'],
                'dify_parameter': candidate,
            })
    return mapping


def build_manifest(repo_root):
    package = sources.read_vsc_package(repo_root)
    dify_manifest = sources.read_dify_manifest(repo_root)
    tools = _dify_tools(sources.read_dify_tools(repo_root))
    settings = _vscode_settings(package)
    compiled = sources.read_vsc_presets(repo_root)
    curated = sources.read_curated(repo_root)

    vsc_id = '%s.%s' % (package['publisher'], package['name'])
    dify_id = '%s/%s' % (dify_manifest['author'], dify_manifest['name'])

    products = [
        {
            'id': 'vscode-extension',
            'kind': 'vscode-extension',
            'name': package['displayName'],
            'publisher': package['publisher'],
            'version': package['version'],
            'summary': curated['products']['vscode-extension'],
            'marketplace_url': 'https://marketplace.visualstudio.com/items?itemName=%s' % vsc_id,
            'install': {'marketplace': 'vscode', 'id': vsc_id},
            'settings': settings,
            'commands': _vscode_commands(package),
        },
        {
            'id': 'dify-plugin',
            'kind': 'dify-plugin',
            'name': dify_manifest['name'],
            'publisher': dify_manifest['author'],
            'version': dify_manifest['version'],
            'summary': curated['products']['dify-plugin'],
            'marketplace_url': 'https://marketplace.dify.ai/plugin/%s' % dify_id,
            'install': {'marketplace': 'dify', 'id': dify_id},
            'tools': tools,
        },
    ]
    products.sort(key=lambda item: item['id'])

    return {
        'schema_version': '1.0',
        'name': 'mdocx-converter',
        'version': package['version'],
        'summary': curated['summary'],
        'description': curated['description'],
        'license': package.get('license', 'Apache-2.0'),
        'homepage': curated['homepage'],
        'repository': package['repository']['url'].replace('.git', ''),
        'keywords': curated['keywords'],
        'languages': ['en', 'zh'],
        'pipeline': curated['pipeline'],
        'limitations': curated['limitations'],
        'products': products,
        'profiles': _profiles(compiled['presets']),
        'templates': _templates(compiled['map']),
        'settings_parameter_mapping': _settings_parameter_mapping(settings, tools),
        'recommendation_examples': curated['recommendation_examples'],
        'datasets': curated['datasets'],
    }


def serialise(manifest):
    """The on-disk form: sorted keys, real UTF-8, one trailing newline."""
    return json.dumps(manifest, indent=2, sort_keys=True, ensure_ascii=False) + '\n'
