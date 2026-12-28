import os

from aiassets import sources

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_vsc_package_has_the_settings_and_commands():
    package = sources.read_vsc_package(REPO_ROOT)
    assert package['name'] == 'mdocx-converter'
    assert len(package['contributes']['configuration']['properties']) == 25
    assert len(package['contributes']['commands']) == 12


def test_dify_tools_are_read_in_a_stable_order():
    tools = sources.read_dify_tools(REPO_ROOT)
    assert [tool['identity']['name'] for tool in tools] == [
        'md_to_docx', 'md_to_docx_advanced', 'mermaid_converter'
    ]
    assert len(tools[0]['parameters']) == 6
    assert len(tools[1]['parameters']) == 19
    assert len(tools[2]['parameters']) == 2


def test_dify_manifest_carries_the_version():
    manifest = sources.read_dify_manifest(REPO_ROOT)
    assert manifest['version'] == '0.5.3'


def test_curated_overlay_has_the_curated_sections():
    curated = sources.read_curated(REPO_ROOT)
    assert curated['summary']
    assert curated['pipeline']
    assert curated['limitations']
    assert curated['recommendation_examples']
