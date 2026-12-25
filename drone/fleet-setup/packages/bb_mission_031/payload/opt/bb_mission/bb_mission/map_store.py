"""Maps on the drone's disk, by sha; the active map; nothing is ever deleted (17.11.2026).

    <root>/maps/<sha>.txt    map.txt in the detector's 8-column format (bbmap.to_map_txt)
    <root>/maps/<sha>.json   the same map as JSON (name kept here, not in map.txt)
    <root>/active.json       {"sha", "name", "n", "since"} -- written atomically (tmp + os.replace)
    <root>/history.jsonl     every activation, appended
"""
import json
import os
import time

from . import bbmap


class MapStore:
    def __init__(self, root):
        self.root = root
        os.makedirs(os.path.join(root, 'maps'), exist_ok=True)

    def _write_new(self, path, text):
        if os.path.exists(path):
            with open(path, encoding='utf-8') as f:
                if f.read() != text:
                    raise RuntimeError('file %s already exists and differs — not overwriting' % path)
            return
        tmp = path + '.tmp'
        with open(tmp, 'w', encoding='utf-8', newline='\n') as f:
            f.write(text)
        os.replace(tmp, path)

    def put(self, mp):
        """Store the map (if new) and make it active. Returns the active record."""
        sha = bbmap.map_sha(mp)
        self._write_new(os.path.join(self.root, 'maps', sha + '.txt'), bbmap.to_map_txt(mp))
        self._write_new(os.path.join(self.root, 'maps', sha + '.json'), bbmap.to_json(mp) + '\n')
        rec = {'sha': sha, 'name': mp.get('name', ''), 'n': len(mp['markers']), 'since': time.strftime('%Y-%m-%d %H:%M:%S')}
        tmp = os.path.join(self.root, 'active.json.tmp')
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(rec, f, ensure_ascii=False)
        os.replace(tmp, os.path.join(self.root, 'active.json'))
        with open(os.path.join(self.root, 'history.jsonl'), 'a', encoding='utf-8') as f:
            f.write(json.dumps(rec, ensure_ascii=False) + '\n')
        return rec

    def active_record(self):
        p = os.path.join(self.root, 'active.json')
        if not os.path.exists(p):
            return None
        with open(p, encoding='utf-8') as f:
            return json.load(f)

    def active_map(self):
        rec = self.active_record()
        if not rec:
            return None
        with open(os.path.join(self.root, 'maps', rec['sha'] + '.json'), encoding='utf-8') as f:
            mp = bbmap.from_json(f.read())
        if bbmap.map_sha(mp) != rec['sha']:
            raise RuntimeError('the active map on disk does not match its sha')
        return mp
