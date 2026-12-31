import unittest
from tailoring.b35_space_ledger import extend, summarize


def node(name, free, body=None):
    return {'docx_sha256': name, 'pdf_sha256': name+'pdf', 'free_pt': free,
            'body_box_pt': body or [600, 800, 40, 40, 40, 40]}


class SpaceLedgerTests(unittest.TestCase):
    def test_only_selected_branch(self):
        a, b, c, alternative = node('a', 5.88), node('b', 19.08), node('c', 7.53), node('d', 30)
        path = extend([], a, b, 'merge', 'neutral_frontier')
        other = extend(path, b, alternative, 'other', 'best_feasible')
        chosen = extend(path, b, c, 'restore', 'best_feasible')
        result = summarize(chosen, a, c)
        self.assertEqual(result['net_recovered_pt'], 13.2)
        self.assertEqual(result['net_consumed_pt'], 11.55)
        self.assertEqual(result['remaining_pt'], 7.53)
        self.assertIsNone(summarize(other, a, c))
        self.assertEqual(len(path), 1)

    def test_missing_or_incompatible_geometry(self):
        a, b = node('a', 1), node('b', 2, [600, 800, 30, 40, 40, 40])
        self.assertIsNone(extend([], a, b, 'merge', 'best_feasible'))
        self.assertIsNone(extend([], a, None, 'merge', 'best_feasible'))
        self.assertIsNone(summarize([], a, b))
        self.assertIsNone(summarize(None, a, a))


    def test_selected_binding_rejects_stale_and_unadopted_artifacts(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from copy import deepcopy
        from tailoring.b35_space_ledger import snapshot, bind_selected_campaign_path
        from hashlib import sha256
        with TemporaryDirectory() as tmp:
            doc, pdf = Path(tmp)/'a.docx', Path(tmp)/'a.pdf'
            doc.write_bytes(b'doc'); pdf.write_bytes(b'pdf')
            fit = {'docx_path': str(doc), 'pdf_path': str(pdf), 'fit_one_page': True,
                   'page_count': 1, 'generation_id': 'g', 'layout_geometry': {'pages': [
                       {'page_size_pt': [600, 800], 'margins_pt': dict.fromkeys(('left','top','right','bottom'),40),
                        'unused_bottom_body_pt': 19.08}]}}
            b = snapshot(fit, sha256(b'doc').hexdigest())
            a = {**b, 'docx_sha256': 'a'*64, 'pdf_sha256': 'b'*64, 'free_pt': 5.88}
            path = summarize(extend([], a, b, 'merge', 'best_feasible'), a, b)
            fit['b228_live_joint'] = {'adopted': True, 'incumbent_docx_sha256': a['docx_sha256'],
                'adopted_docx_sha256': b['docx_sha256'], 'adopted_pdf_sha256': b['pdf_sha256'],
                'campaign': {'best_feasible_space_path': path, 'best_feasible': {**b, 'status': 'verified_feasible'}}}
            self.assertEqual(bind_selected_campaign_path(fit)['net_recovered_pt'], 13.2)
            for changes in ({'adopted': False}, {'final_restoration': {'adopted': True}},
                            {'adopted_pdf_sha256': 'c'*64}):
                other = deepcopy(fit); other['b228_live_joint'].update(changes)
                self.assertIsNone(bind_selected_campaign_path(other))
            other = deepcopy(fit); other['retained_selected_base'] = True
            self.assertIsNone(bind_selected_campaign_path(other))
            path['transitions'][0]['parent'] = b
            self.assertIsNone(bind_selected_campaign_path(fit))
            path['transitions'][0]['parent'] = a
            pdf.write_bytes(b'changed')
            self.assertIsNone(bind_selected_campaign_path(fit))

    def test_current_restoration_path_stitches_exact_two_hash_boundary(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from copy import deepcopy
        from tailoring.b35_space_ledger import snapshot, bind_selected_campaign_path
        from hashlib import sha256
        with TemporaryDirectory() as tmp:
            doc, pdf = Path(tmp)/'final.docx', Path(tmp)/'final.pdf'
            doc.write_bytes(b'final doc'); pdf.write_bytes(b'final pdf')
            fit = {'docx_path': str(doc), 'pdf_path': str(pdf), 'fit_one_page': True,
                   'page_count': 1, 'generation_id': 'g', 'layout_geometry': {'pages': [
                   {'page_size_pt': [600, 800], 'margins_pt': dict.fromkeys(('left','top','right','bottom'),40),
                    'unused_bottom_body_pt': 7.5}]}}
            end = snapshot(fit, sha256(doc.read_bytes()).hexdigest())
            a = {**end, 'docx_sha256': 'a'*64, 'pdf_sha256': 'b'*64, 'free_pt': 5.5}
            middle = {**end, 'docx_sha256': 'c'*64, 'pdf_sha256': 'd'*64, 'free_pt': 22.5}
            def segment(start, terminal, strategy):
                return {'best_feasible_space_path': summarize(extend([], start, terminal, strategy, 'best_feasible'), start, terminal),
                        'best_feasible': {**terminal, 'status': 'verified_feasible'}}
            restoration = {'adopted': True, 'version': 'b250ef2-final-density-v2', 'campaign': segment(middle,end,'add'),
                           'pre_restoration_docx_sha256': middle['docx_sha256'], 'pre_restoration_pdf_sha256': middle['pdf_sha256'],
                           'incumbent_docx_sha256': middle['docx_sha256'], 'incumbent_pdf_sha256': middle['pdf_sha256'],
                           'adopted_docx_sha256': end['docx_sha256'], 'adopted_pdf_sha256': end['pdf_sha256'],
                           'final_docx_sha256': end['docx_sha256'], 'final_pdf_sha256': end['pdf_sha256']}
            joint = {'adopted': True, 'incumbent_docx_sha256': a['docx_sha256'], 'incumbent_pdf_sha256': a['pdf_sha256'],
                     'adopted_docx_sha256': end['docx_sha256'], 'adopted_pdf_sha256': end['pdf_sha256'],
                     'campaign': segment(a,middle,'compact'), 'final_restoration': restoration}
            fit['b228_live_joint'] = joint
            path = bind_selected_campaign_path(fit)
            self.assertEqual(path['net_recovered_pt'], 17)
            self.assertEqual(path['net_consumed_pt'], 15)
            self.assertEqual(len(path['transitions']), 2)
            for field in ('pre_restoration_pdf_sha256', 'final_pdf_sha256', 'version'):
                bad = deepcopy(fit)
                bad['b228_live_joint']['final_restoration'][field] = 'foreign'
                self.assertIsNone(bind_selected_campaign_path(bad))
            retained = deepcopy(fit)
            retained['b228_live_joint'].update(campaign={}, incumbent_docx_sha256=middle['docx_sha256'],
                                              incumbent_pdf_sha256=middle['pdf_sha256'])
            self.assertEqual(bind_selected_campaign_path(retained)['net_consumed_pt'], 15)
            self.assertEqual(bind_selected_campaign_path(retained)['net_recovered_pt'], 0)

    def test_resume_exact_endpoint_without_double_counting(self):
        from tailoring.b35_space_ledger import resume_path
        from copy import deepcopy
        a, b, c = [dict(node(k*64, free), pdf_sha256=p*64)
                   for k, p, free in [('a','d',3), ('b','e',14), ('c','f',3)]]
        edges = extend(extend([], a, b, 'merge', 'neutral_frontier'), b, c, 'restore', 'best_feasible')
        saved = summarize(edges, a, c)
        fallback = extend([], a, c, 'restore', 'best_feasible')
        restored = resume_path(saved, a, c, fallback)
        self.assertEqual(restored, edges)
        self.assertEqual(summarize(restored, a, c)['net_recovered_pt'], 11)
        self.assertEqual(summarize(restored, a, c)['net_consumed_pt'], 11)
        self.assertIs(resume_path(saved, b, c, fallback), fallback)
        self.assertIs(resume_path(saved, a, dict(c, pdf_sha256='0'*64), fallback), fallback)
        broken = deepcopy(saved); broken['transitions'][1]['parent'] = a
        self.assertIs(resume_path(broken, a, c, fallback), fallback)
        self.assertIs(resume_path(None, a, c, fallback), fallback)
        cycle = extend(extend(edges, c, b, 'retry', 'neutral_frontier'), b, c, 'retry', 'best_feasible')
        self.assertIs(resume_path(summarize(cycle, a, c), a, c, fallback), fallback)
