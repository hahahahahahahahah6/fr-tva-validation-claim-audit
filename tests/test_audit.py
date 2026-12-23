import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from fr_tva_validation_claim_audit.audit import audit, claims, evidence, prose


class AuditTests(unittest.TestCase):
    def test_claims(self):
        for subject in ('French TVA', 'France TVA', 'FR TVA', 'fr.tva', 'French VAT number', 'numero de TVA intracommunautaire'):
            with self.subTest(subject=subject):
                self.assertEqual(claims('We validate ' + subject), (True, False))
                self.assertEqual(claims(subject + ' is verified'), (True, False))
                self.assertEqual(claims('We do not check ' + subject), (False, True))
        self.assertEqual(claims('We validate establishment number'), (False, False))
        self.assertEqual(claims(prose('```python\nvalidate French TVA\n```\n~~~\ncheck fr.tva\n~~~')), (False, False))

    def test_evidence(self):
        for source in ('import stdnum.fr.tva\nstdnum.fr.tva.validate(x)', 'import stdnum.fr.tva as c\nc.is_valid(x)', 'from stdnum.fr import tva as c\nc.validate(x)', 'from stdnum.fr.tva import validate as v\nv(x)', 'validate_fr_tva(x)', 'is_valid_french_tva(x)', 'check_france_tva(x)', 'validate_french_vat(x)'):
            self.assertTrue(evidence(source), source)
        for source in ('from stdnum.fr.tva import validate as v\nv = other\nv(x)', 'from stdnum.fr import tva as c\nc = other\nc.validate(x)', 'validate_fr_tva = other\nvalidate_fr_tva(x)', 'broken !'):
            self.assertFalse(evidence(source), source)
        for module in ('stdnum.fr.siren', 'stdnum.fr.accise', 'stdnum.fr.nif', 'stdnum.fr.nir', 'stdnum.fr.rcs', 'stdnum.fr.siret', 'stdnum.ch.vat'):
            for source in (f'import {module}\n{module}.validate(x)', f'import {module} as c\nc.is_valid(x)', f'from {module} import validate as validate_tva\nvalidate_tva(x)', f'from {module.rsplit(".", 1)[0]} import {module.rsplit(".", 1)[1]} as c\nc.validate(x)'):
                self.assertFalse(evidence(source), source)

    def test_findings_and_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'README.md').write_text('We validate French TVA.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            (root / 'tests').mkdir()
            (root / 'tests/test_sample.py').write_text('from stdnum.fr.tva import validate\nvalidate(x)\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            cmd = [sys.executable, '-m', 'fr_tva_validation_claim_audit', 'audit', temp]
            env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
            def run(*args):
                return subprocess.run(cmd + list(args), env=env, text=True, capture_output=True)
            finding = 'documented-fr-tva-validation-claim-false'
            self.assertEqual(run().returncode, 1)
            self.assertEqual(run('--ignore', finding).returncode, 0)
            self.assertEqual(json.loads(run('--json', '--verbose').stdout)['findings'][0]['id'], finding)
            (root / 'README.md').write_text('It does not validate French TVA.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            (root / 'app.py').write_text('from stdnum.fr.tva import is_valid\nis_valid(x)\n')
            self.assertEqual(audit(root)['findings'][0]['id'], 'documented-no-fr-tva-validation-claim-false')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            (root / 'README.md').write_text('We check French TVA.\n')
            self.assertFalse(audit(root)['findings'])
            self.assertEqual(run('--bad').returncode, 2)
            self.assertEqual(subprocess.run(cmd[:-1] + [str(root / 'missing')], env=env, capture_output=True).returncode, 2)

    def test_self_audit_and_version(self):
        self.assertFalse(audit(ROOT)['findings'])
        env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
        result = subprocess.run([sys.executable, '-m', 'fr_tva_validation_claim_audit', '--version'], env=env, text=True, capture_output=True)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, '0.1.0'))
        for args in (['audit', str(ROOT)], [str(ROOT)]):
            result = subprocess.run([sys.executable, '-m', 'fr_tva_validation_claim_audit'] + args, env=env, text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)



@unittest.skipUnless(importlib.util.find_spec('stdnum'), 'python-stdnum not installed')
class LiveFacts(unittest.TestCase):
    def test_interface(self):
        import pkgutil
        import stdnum.fr
        from stdnum.fr import tva
        self.assertTrue({'accise', 'nif', 'nir', 'rcs', 'siren', 'siret', 'tva'}.issubset({m.name for m in pkgutil.iter_modules(stdnum.fr.__path__)}))
        for name in ('compact', 'validate', 'is_valid', 'to_siren'):
            self.assertTrue(callable(getattr(tva, name)))
        for name in ('format', 'calc_check_digit', 'calc_check_digits', 'checksum', 'info', 'split', 'mask', 'get_type'):
            self.assertFalse(hasattr(tva, name), name)

    def test_valid_and_errors(self):
        from stdnum.fr import tva
        from stdnum.exceptions import InvalidFormat, InvalidLength, InvalidChecksum
        for value, expected in (('23334175221', '23334175221'), ('FR23334175221', '23334175221'), ('Fr 40 303 265 045', '40303265045'), ('k7399859412', 'K7399859412'), ('4Z123456782', '4Z123456782'), ('34000123456', '34000123456'), ('12000000000', '12000000000'), ('\t23-334.175.221\n', '23334175221'), ('２３３３４１７５２２１', '23334175221')):
            self.assertEqual(tva.validate(value), expected)
            self.assertTrue(tva.is_valid(value))
        for error, values in ((InvalidFormat, ('', ' ', 'FR', 'IO334175221', 'OI334175221', '2333417522A', 'abcdefghijk')), (InvalidLength, ('2333417522', '233341752211', 'FR123')), (InvalidChecksum, ('84323140391', 'ZZ123456782', 'AA123456782', '00000000000', '14123456783'))):
            for value in values:
                with self.subTest(value=value), self.assertRaises(error):
                    tva.validate(value)
                self.assertFalse(tva.is_valid(value))

    def test_helpers(self):
        from stdnum.fr import tva
        from stdnum.exceptions import InvalidComponent
        for value, expected in (('', ''), ('abc', 'ABC'), ('FR', ''), ('FR123', '123'), ('FRA123', 'A123'), ('FRFR123', 'FR123'), ('23-334', '23334'), ('23.334', '23334'), ('23/334', '23/334'), ('23_334', '23_334')):
            self.assertEqual(tva.compact(value), expected)
        for value, expected in (('23334175221', '334175221'), ('Fr 40 303 265 045', '303265045'), ('K7399859412', '399859412'), ('', ''), ('12', ''), ('123', '3'), ('abc', 'C')):
            self.assertEqual(tva.to_siren(value), expected)
        for value in ('12000000000', '34000123456'):
            with self.assertRaises(InvalidComponent):
                tva.to_siren(value)
