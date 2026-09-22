"""Relocated data reaches the real monitor argument parser without source edits."""
from contextlib import redirect_stdout
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from gmx_pilot import shared_market_verification as verification


class PreparationReached(Exception):
    pass


class SharedMarketPathTests(unittest.TestCase):
    def inspect_preparation(self, directory, **overrides):
        captured={}
        def intercept(args, stack):
            captured.update(vars(args))
            raise PreparationReached
        with patch.object(verification,'prepare',side_effect=intercept):
            with self.assertRaises(PreparationReached):
                verification.run(Path(directory)/'evidence',Path(directory)/'config.json',128,**overrides)
        return captured

    def test_relocated_paths_and_omitted_defaults_reach_preparation(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            overrides=dict(data_root=root/'canonical',expanded=root/'accounting',
                           selection=root/'selection.json',coverage=root/'coverage.json')
            args=self.inspect_preparation(root,**overrides)
            for name,path in overrides.items(): self.assertEqual(args[name],path)
            self.assertEqual(args['driver'],'fixture')
            default_args=verification.runner_parser().parse_args(['--driver','fixture','--out',str(root/'unused')])
            default_result=self.inspect_preparation(root)
            for name in overrides: self.assertEqual(default_result[name],getattr(default_args,name))

    def test_cli_accepts_and_forwards_relocated_paths(self):
        arguments=['verify','--out','evidence','--config','config.json','--expected-features','128',
                    '--data-root','canonical','--expanded','accounting',
                    '--selection','selection.json','--coverage','coverage.json']
        with patch.object(sys,'argv',arguments),patch.object(verification,'run',return_value={'status':'checked'}) as run:
            with redirect_stdout(io.StringIO()): verification.main()
        run.assert_called_once_with(Path('evidence'),Path('config.json'),128,
            data_root=Path('canonical'),expanded=Path('accounting'),
            selection=Path('selection.json'),coverage=Path('coverage.json'))


if __name__=='__main__': unittest.main()
