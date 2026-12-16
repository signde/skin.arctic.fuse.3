"""Copy one Kodi profile's AF3 preferences while both skins are inactive."""
import json
import re
import tempfile
from pathlib import Path
from xml.etree import ElementTree as ET


OLD = 'skin.arctic.fuse.3'
NEW = 'skin.arctic.fuse.3.signde'
TITLE = 'signde AF3 Migration'
VARIABLES = Path('script.skinvariables')

# Remap skin paths and Skin Variables links, leaving labels and web URLs alone.
REFERENCE = re.compile(
    r'(?P<prefix>addons/|addon_data/|nodes/|logins/|\bskin(?:id)?=|Addon\.OpenSettings\()'
    + re.escape(OLD) + r'(?=$|[-/&,)\s"])', re.IGNORECASE)


def remap(value):
    return REFERENCE.sub(lambda match: match['prefix'] + NEW, value)


def skin_settings(source):
    root = ET.fromstring(source)
    if root.tag != 'settings' or root.find('setting') is None:
        raise ValueError('Invalid AF3 settings')
    for item in list(root):
        key = item.get('id', '').lower()
        # The new skin must generate its own includes and profile dispatcher.
        if key in ('script-skinvariables-kodiprofile', 'skinunsupported') or (
                key.startswith('script-skin') and key.endswith(('-hash', '-checksum'))):
            root.remove(item)
        elif key == 'currentskin':
            item.text = NEW
        elif item.text:
            item.text = remap(item.text)
    return ET.tostring(root, encoding='utf-8', xml_declaration=True)


def preferences(data):
    """Return source and destination paths relative to the current addon_data."""
    yield Path(OLD, 'settings.xml'), Path(NEW, 'settings.xml')
    for folder, suffix in [(VARIABLES, '-viewtypes.json'),
                           (VARIABLES / 'logins', '/skinusers.json')]:
        source = folder / (OLD + suffix)
        if (data / source).exists():
            yield source, folder / (NEW + suffix)
    nodes = VARIABLES / 'nodes'
    for folder in (data / nodes).glob(OLD + '*'):
        # Skin Variables appends "-<skin user>" for separate user menus.
        if folder.name != OLD and not folder.name.startswith(OLD + '-'):
            continue
        target = nodes / (NEW + folder.name[len(OLD):])
        for path in folder.glob('*.json'):
            yield path.relative_to(data), target / path.name


def prepare(data):
    files = {}
    for source, target in preferences(data):
        for relative in (source, target):
            path = data / relative
            if path.resolve() != path or (path.exists() and not path.is_file()):
                raise ValueError('Unexpected path in AF3 preferences')
        raw = (data / source).read_bytes()
        if source.suffix == '.xml':
            files[target] = skin_settings(raw)
        else:
            text = remap(raw.decode('utf-8-sig'))
            json.loads(text)  # Validate all input before changing any files.
            files[target] = text.encode('utf-8')
    return files


def install(data, files):
    """Stage complete files first. Preserve replaced files for rollback."""
    replaced = [path for path in files if (data / path).exists()]
    backup = None
    with tempfile.TemporaryDirectory(dir=str(data)) as temp:
        stage = Path(temp)
        for path, content in files.items():
            (stage / path).parent.mkdir(parents=True, exist_ok=True)
            (stage / path).write_bytes(content)
        if replaced:
            backup = Path(tempfile.mkdtemp(prefix='af3-backup-', dir=str(data.parent)))
            for path in replaced:
                (backup / path).parent.mkdir(parents=True, exist_ok=True)
                (backup / path).write_bytes((data / path).read_bytes())
        written = []
        try:
            for path in files:
                (data / path).parent.mkdir(parents=True, exist_ok=True)
                (stage / path).replace(data / path)
                written.append(path)
        except OSError:
            for path in reversed(written):
                if path in replaced:
                    (backup / path).replace(data / path)
                else:
                    (data / path).unlink()
            raise
    return backup


def main():
    import xbmc
    import xbmcgui
    import xbmcvfs

    dialog = xbmcgui.Dialog()
    if xbmc.getSkinDir() in (OLD, NEW):
        dialog.ok(TITLE, 'Switch to Estuary first so Kodi can save and close Arctic Fuse 3. Then run the migration command again.')
        return
    if not xbmc.getCondVisibility('System.HasAddon(' + NEW + ')'):
        dialog.ok(TITLE, 'Install the signde version of Arctic Fuse 3 first. Choose No when Kodi asks to switch skins.')
        return
    data = Path(xbmcvfs.translatePath('special://profile/addon_data/')).resolve()
    if not (data / OLD / 'settings.xml').is_file():
        dialog.ok(TITLE, 'No previous Arctic Fuse 3 settings were found in this Kodi profile.')
        return
    try:
        files = prepare(data)
        message = 'Copy this profile’s AF3 setup to the signde skin? Your original files will stay in place.'
        if any((data / path).exists() for path in files):
            message += '[CR]Matching signde files will be backed up and replaced.'
        if not dialog.yesno(TITLE, message):
            return
        backup = install(data, files)
    except (OSError, ValueError, ET.ParseError) as exc:
        xbmc.log(f'{TITLE} failed: {exc}', xbmc.LOGERROR)
        dialog.ok(TITLE, 'Could not copy the settings. Your original AF3 files are unchanged. See the Kodi log for details.')
        return
    message = 'Settings copied. Switch to the signde version of Arctic Fuse 3 and let it rebuild your menus.'
    if backup:
        message += f'[CR][CR]Previous signde files saved in {backup}'
    dialog.ok(TITLE, message)


if __name__ == '__main__':
    main()
