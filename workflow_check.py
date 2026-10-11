#!/usr/bin/env python3
"""Check synthetic tool workflows; these are not LLM quality measurements."""
import argparse
import datetime as dt
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
import shutil
import time

HERE = Path(__file__).resolve().parent


class GalleryParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.images = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'a' and 'gallery' in attrs.get('class', '').split():
            href = attrs.get('href')
            if href and href not in self.images:
                self.images.append(href)


def check_images(output):
    start = time.perf_counter()
    fixture = HERE / 'fixtures'
    reference = json.loads((fixture / 'reference.json').read_text())
    parser = GalleryParser()
    parser.feed((fixture / 'listing.html').read_text(encoding='utf-8'))
    manifest = []
    for name in parser.images:
        # Fixture-only access. Do not allow HTML to escape the fixture directory.
        source = (fixture / name).resolve()
        if source.parent != fixture.resolve():
            raise ValueError('Unsafe fixture path: ' + name)
        payload = source.read_bytes()
        if not payload.startswith(b'\x89PNG\r\n\x1a\n'):
            raise ValueError('Not a PNG: ' + name)
        shutil.copyfile(source, output / name)
        manifest.append({'file': name, 'bytes': len(payload),
                         'sha256': hashlib.sha256(payload).hexdigest()})
    passed = parser.images == reference['listing_images'] and all(
        entry['sha256'] == reference['sha256'][entry['file']] for entry in manifest)
    return {'workflow': 'IMG-01', 'pass': passed, 'wall_s': time.perf_counter() - start,
            'manifest': manifest, 'limitation': 'Synthetic local retrieval only; no live website or model used. PNG signature/hash checked, not full decoding.'}


def check_pdf(output, device):
    import torch
    from docling.datamodel.accelerator_options import AcceleratorDevice, AcceleratorOptions
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions
    from docling.document_converter import DocumentConverter, PdfFormatOption
    if device == 'cuda' and not torch.cuda.is_available():
        raise RuntimeError('CUDA requested but unavailable; refusing silent CPU fallback')
    options = PdfPipelineOptions()
    options.accelerator_options = AcceleratorOptions(
        num_threads=4, device=AcceleratorDevice.CUDA if device == 'cuda' else AcceleratorDevice.CPU)
    options.do_ocr = False
    options.do_table_structure = True
    start = time.perf_counter()
    converter = DocumentConverter(format_options={
        InputFormat.PDF: PdfFormatOption(pipeline_options=options)})
    result = converter.convert(HERE / 'fixtures/synthetic-invoice.pdf')
    markdown = result.document.export_to_markdown()
    (output / 'invoice.md').write_text(markdown, encoding='utf-8')
    required = ['R-104', '100.00', '19.00', '119.00', '16 October 2026', 'Lena', 'Omar']
    missing = [text for text in required if text not in markdown]
    return {'workflow': 'PDF-01', 'pass': not missing, 'device': device,
            'wall_s_including_initialization_and_possible_model_download': time.perf_counter() - start,
            'missing_required_strings': missing,
            'limitation': 'Basic content-preservation check only; table cells and reading order need review. Cold plumbing timing, not steady-state GPU performance.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('workflow', choices=['images', 'pdf'])
    parser.add_argument('--device', choices=['cpu', 'cuda'], default='cpu')
    args = parser.parse_args()
    stamp = dt.datetime.now().astimezone().strftime('%Y-%m-%d-%H-%M-%S-%f')
    output = HERE / 'results' / (stamp + '-' + args.workflow)
    output.mkdir(parents=True, exist_ok=False)
    try:
        result = check_images(output) if args.workflow == 'images' else check_pdf(output, args.device)
    except Exception as exc:
        result = {'workflow': args.workflow, 'pass': False, 'error': str(exc)}
    result['output'] = str(output)
    (output / 'outcome.json').write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result['pass'] else 1)


if __name__ == '__main__':
    main()
