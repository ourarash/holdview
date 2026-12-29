"""Immutable pasted chat images, shared by all agent transports."""
import base64
from io import BytesIO
import re

from PIL import Image

from .store import digest

MAX_BYTES = 8_000_000
MAX_IMAGES = 5
IMAGE_PATH = re.compile(r'chats/images/[a-f0-9]{64}\.(png|jpg)')


def upload(store, data):
    try:
        header, encoded = str(data.get('data', '')).split(',', 1)
        if header not in {'data:image/png;base64', 'data:image/jpeg;base64'}:
            raise ValueError()
        if len(encoded) > (MAX_BYTES + 2) // 3 * 4:
            raise ValueError('Image must be smaller than 8 MB')
        raw = base64.b64decode(encoded, validate=True)
        if len(raw) > MAX_BYTES:
            raise ValueError('Image must be smaller than 8 MB')
        with Image.open(BytesIO(raw)) as picture:
            if picture.format not in {'PNG', 'JPEG'} or picture.width * picture.height > 25_000_000:
                raise ValueError('Use a PNG or JPEG image smaller than 25 megapixels')
            width, height, kind = picture.width, picture.height, picture.format
            picture.verify()
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        raise ValueError(str(exc) if 'smaller than' in str(exc) else 'Paste a valid PNG or JPEG image') from None
    checksum = digest(raw)
    path = f'chats/images/{checksum}.' + ('png' if kind == 'PNG' else 'jpg')
    target = store.path(path)
    with store.lock:
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            target.write_bytes(raw)
    return {'path': path, 'hash': checksum, 'name': str(data.get('name') or 'Pasted image')[:120],
            'width': width, 'height': height, 'media_type': 'image/png' if kind == 'PNG' else 'image/jpeg'}


def resolve(store, images):
    if not isinstance(images, list) or len(images) > MAX_IMAGES:
        raise ValueError('Attach up to five images per message')
    result = []
    for image in images:
        if not isinstance(image, dict) or not IMAGE_PATH.fullmatch(str(image.get('path', ''))):
            raise ValueError('Choose an image pasted into this chat')
        target = store.path(image['path'])
        if not target.is_file() or target.stat().st_size > MAX_BYTES or target.stem != image.get('hash') or digest(target.read_bytes()) != image.get('hash'):
            raise ValueError('A pasted image is missing or changed; paste it again')
        result.append({k: image[k] for k in ('path', 'hash', 'name', 'width', 'height', 'media_type') if k in image})
    return result


def context(store, images, history=()):
    combined = list(images)
    for message in reversed(history):
        for image in message.get('images') or []:
            if not any(existing['path'] == image.get('path') for existing in combined) and len(combined) < MAX_IMAGES:
                combined.append(image)
    return resolve(store, combined)


def image_file(store, path):
    if not IMAGE_PATH.fullmatch(str(path)):
        raise ValueError('Choose a pasted chat image')
    return store.path(path)
