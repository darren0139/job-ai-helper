import json
from hashlib import sha256
from io import BytesIO
import unittest

from docx import Document

from tailoring.owned_application_recognition_development import api_development, deployment, fullstack_project
from tailoring.verified_project_evidence_v1 import ProjectEvidence, read_project_evidence, verified_library_evidence


FRONT = 'Built React frontend ticket editing for HelpDesk.'
BACK = 'Implemented FastAPI backend ticket endpoints for HelpDesk.'
BRIDGE = 'Connected the React ticket editor to the FastAPI backend ticket endpoints in HelpDesk.'
EXPLICIT = ('Built a full-stack request tracker with React frontend and FastAPI backend, '
            'spanning application features and automated tests.')
IMPACT = ('Built full-stack application features in a team project, connecting frontend workflows '
          'with secure database access and real-time backend queries.')
CI = ('Built 30-job corpus regression/audit tooling and GitHub Actions CI across Windows/Ubuntu '
      'to validate scoring, taxonomy resolution, sessions, and UI workflows.')


def document_evidence(groups):
    document = Document()
    document.add_paragraph('PROJECTS')
    for title, bullets in groups.items():
        document.add_paragraph(title)
        for bullet in bullets:
            document.add_paragraph(bullet, style='List Bullet')
    document.add_paragraph('SKILLS')
    buffer = BytesIO()
    document.save(buffer)
    content = buffer.getvalue()
    digest = sha256(content).hexdigest()
    projects = {title.casefold(): title for title in groups}
    return content, digest, projects


def library_evidence(records):
    payload = json.dumps({'format': 'verified-project-evidence-v1', 'applicant_scope': 'fixture',
                          'records': records}).encode()
    return verified_library_evidence(payload, expected_sha256=sha256(payload).hexdigest(),
                                     project_ids={'helpdesk'})


class OwnedRecognitionDevelopmentTests(unittest.TestCase):
    def test_exact_docx_composite_proves_owned_relationship(self):
        content, digest, titles = document_evidence({'HelpDesk': [FRONT, BACK, BRIDGE]})
        records = read_project_evidence(content, expected_sha256=digest, project_titles=titles)
        out = fullstack_project('helpdesk', records, actual_document_only=True)
        self.assertEqual(out.label, 'direct')
        self.assertEqual(out.evidence_ids, tuple(r.evidence_id for r in records))
        for record in records:
            self.assertNotEqual(fullstack_project('helpdesk', [record]).label, 'direct')
        with self.assertRaisesRegex(ValueError, 'bytes differ'):
            read_project_evidence(content, expected_sha256='0' * 64, project_titles=titles)

    def test_same_feature_and_ownership_are_required(self):
        for titles in ({'HelpDesk': [FRONT, BRIDGE], 'Payroll': [BACK]},
                       {'HelpDesk': [FRONT, BRIDGE, 'Implemented FastAPI backend payroll endpoints']},
                       {'HelpDesk': [FRONT, BACK, 'Connected React ticket editing to an external FastAPI backend']},
                       {'HelpDesk': [FRONT, BACK]}):
            with self.subTest(titles=titles):
                content, digest, projects = document_evidence(titles)
                records = read_project_evidence(content, expected_sha256=digest, project_titles=projects)
                self.assertEqual(fullstack_project('helpdesk', records).label, 'transferable')

    def test_library_impact_is_explicitly_verified_and_never_document_evidence(self):
        impact = {'kind': 'impact', 'text': IMPACT, 'project_id': 'helpdesk', 'evidence_id': 'impact',
                  'verification_reference': 'review-1', 'verification_status': 'verified'}
        evidence = library_evidence([impact, {**impact, 'evidence_id': 'draft', 'verification_status': 'draft'}])
        self.assertEqual(fullstack_project('helpdesk', evidence).evidence_ids, ('impact',))
        self.assertEqual(fullstack_project('helpdesk', evidence, actual_document_only=True).label, 'none')

    def test_cross_source_project_composition_stays_out_of_document_projection(self):
        content, digest, projects = document_evidence({'HelpDesk': [FRONT]})
        base = read_project_evidence(content, expected_sha256=digest, project_titles=projects)
        library = library_evidence([
            {'kind': 'bullet', 'text': text, 'project_id': 'helpdesk', 'evidence_id': key,
             'verification_reference': 'known-review', 'verification_status': 'verified'}
            for key, text in (('api', BACK), ('bridge', BRIDGE))
        ])
        self.assertEqual(fullstack_project('helpdesk', (*base, *library)).label, 'direct')
        self.assertEqual(fullstack_project('helpdesk', (*base, *library), actual_document_only=True).label,
                         'transferable')

    def test_adjacent_ci_hypothetical_and_vendor_controls(self):
        for wording in (CI, 'Implemented regression tests for React frontend and FastAPI backend.',
                        'Built an application test suite for React frontend and FastAPI backend end to end.',
                        'Planned a full-stack tracker with React frontend and FastAPI backend.',
                        'Built regression tooling for a full-stack React frontend and FastAPI backend application.',
                        'The vendor built a full-stack React frontend and FastAPI backend portal.'):
            row = ProjectEvidence('e', 'helpdesk', wording, 'resume', 'bullet', 'fixture')
            self.assertEqual(fullstack_project('helpdesk', [row]).label, 'none', wording)
        row = ProjectEvidence('e', 'helpdesk', EXPLICIT, 'resume', 'bullet', 'fixture')
        self.assertEqual(fullstack_project('helpdesk', [row]).label, 'direct')
        row = ProjectEvidence('e', 'helpdesk', FRONT + ' but the backend was not implemented.',
                              'resume', 'bullet', 'fixture')
        self.assertEqual(fullstack_project('helpdesk', [row]).label, 'transferable')

    def test_api_development_and_consumption_have_distinct_evidence(self):
        self.assertEqual(api_development('Implemented REST API endpoints for ticket search.'), 'direct')
        self.assertEqual(api_development('Integrated the vendor API into the ticket search workflow.'), 'transferable')
        for wording in ('Built a dashboard using REST APIs', 'Built tests for REST API endpoints',
                        'Implemented REST API testing tools for endpoints',
                        'Implemented a client wrapper for a vendor API', 'OpenAI API',
                        'Planned REST API endpoints for ticket search'):
            self.assertEqual(api_development(wording), 'none', wording)

    def test_deployment_requires_an_owned_running_target(self):
        self.assertEqual(deployment('Deployed the Flask application to staging.'), 'direct')
        self.assertEqual(deployment('Rolled out the backend service to our Kubernetes cluster.'), 'direct')
        for wording in ('Released a container image to a package registry',
                        'Configured CI/CD for deployment to production',
                        'Built a Docker container image for the app',
                        'Released the application documentation to production',
                        'Planned deployment of the application to staging',
                        'Deployed the build pipeline for the service on Kubernetes'):
            self.assertEqual(deployment(wording), 'none', wording)
