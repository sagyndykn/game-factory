"""Generate bounded, deterministic 2D prototype resources."""
import math
import re
import struct
import wave
import zlib
from pathlib import Path


def validate(spec, objects):
    if not isinstance(spec,dict) or set(spec) != {'sprites','animations','sounds'}:
        raise ValueError('Ресурсы должны содержать sprites, animations и sounds')
    names = set()
    for key, limit in [('sprites',8),('animations',8),('sounds',8)]:
        if not isinstance(spec[key],list) or len(spec[key]) > limit:
            raise ValueError('Превышено количество ресурсов')
        for item in spec[key]:
            if not isinstance(item,dict) or not isinstance(item.get('name'),str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,31}',item['name']):
                raise ValueError('Некорректное имя ресурса')
            if item['name'].lower() in names:
                raise ValueError('Имена ресурсов не должны повторяться')
            names.add(item['name'].lower())
    sprite_names = {x['name'] for x in spec['sprites']}
    object_names = {o['name'] for o in objects}
    for item in spec['sprites']:
        if set(item) != {'name','shape','color'} or item['shape'] not in ('square','circle','diamond','star'):
            raise ValueError('Некорректный спрайт')
        if not isinstance(item['color'],str) or not re.fullmatch(r'#[0-9a-fA-F]{6}',item['color']):
            raise ValueError('Некорректный цвет спрайта')
    for obj in objects:
        if obj.get('sprite') is not None and obj['sprite'] not in sprite_names:
            raise ValueError('Объект ссылается на неизвестный спрайт')
    targets = set()
    for item in spec['animations']:
        if set(item) != {'name','target','preset'} or item['target'] not in object_names or item['preset'] not in ('pulse','bounce'):
            raise ValueError('Некорректная анимация')
        if item['target'] in targets:
            raise ValueError('У объекта может быть одна анимация')
        targets.add(item['target'])
    for item in spec['sounds']:
        if set(item) != {'name','frequency','duration'}:
            raise ValueError('Некорректный звук')
        f,d = item['frequency'],item['duration']
        if type(f) not in (int,float) or not math.isfinite(f) or not 150 <= f <= 1600:
            raise ValueError('Частота должна быть от 150 до 1600 Гц')
        if type(d) not in (int,float) or not math.isfinite(d) or not 0.05 <= d <= 1:
            raise ValueError('Длина звука должна быть от 0,05 до 1 секунды')
    return spec


def png(item):
    rgb = bytes.fromhex(item['color'][1:])
    rows = bytearray()
    for y in range(64):
        rows.append(0)
        for x in range(64):
            px,py=(x-31.5)/31.5,(y-31.5)/31.5
            shape=item['shape']
            inside = (shape=='square' or (shape=='circle' and px*px+py*py <= .88) or
                      (shape=='diamond' and abs(px)+abs(py) <= .95) or
                      (shape=='star' and math.hypot(px,py) <= (.4+.38*abs(math.cos(2.5*math.atan2(py,px))))))
            rows.extend(rgb + bytes([255 if inside else 0]))
    def chunk(kind,data):
        return struct.pack('>I',len(data))+kind+data+struct.pack('>I',zlib.crc32(kind+data)&0xffffffff)
    return (b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',64,64,8,6,0,0,0))+
            chunk(b'IDAT',zlib.compress(bytes(rows)))+chunk(b'IEND',b''))


def write(spec, destination):
    path = Path(destination)
    if path.exists():
        raise ValueError('Каталог создаваемых ресурсов уже существует')
    path.mkdir(parents=True)
    for item in spec['sprites']:
        (path/(item['name']+'.png')).write_bytes(png(item))
    for item in spec['sounds']:
        rate=22050
        count=int(rate*item['duration'])
        with wave.open(str(path/(item['name']+'.wav')),'wb') as output:
            output.setnchannels(1)
            output.setsampwidth(2)
            output.setframerate(rate)
            samples=bytearray()
            for i in range(count):
                fade=min(1.0,i/(rate*.02),(count-i)/(rate*.04))
                value=int(12000*max(0,fade)*math.sin(2*math.pi*item['frequency']*i/rate))
                samples.extend(struct.pack('<h',value))
            output.writeframes(bytes(samples))
