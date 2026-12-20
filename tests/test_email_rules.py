"""Wording below is paraphrased from the kinds of email employers actually send."""
import pytest

from tracker.email_rules import classify, extract_company, extract_role, find_application, same_company

GH, LEVER, ASHBY = "no-reply@us.greenhouse-mail.io", "no-reply@hire.lever.co", "no-reply@ashbyhq.com"


@pytest.mark.parametrize("sender,subject,body,want", [
    (LEVER, "Thank you for your application to Acme",
     "We have received your application for Intern, Autonomy and will review it. "
     "If your experience aligns, we'll be in touch to schedule an interview.", "Applied"),
    (GH, "Thank you for applying to Acme", "If you are selected for an interview, a recruiter will reach out.", "Applied"),
    (GH, "Application Confirmation - Acme", "We appreciate your interest in joining our team.", "Applied"),
    (GH, "Thank you for applying to Acme", "We received your application. Unfortunately we cannot respond to every "
     "applicant.", "Applied"),
    (GH, "Update from Acme", "Thank you for applying for the ML Intern role. After careful consideration, we\u2019ve "
     "decided to move forward with other candidates.", "Rejected"),
    (ASHBY, "Update on Your Interview with Acme", "Thank you for taking the time to interview. We've decided not to "
     "move forward.", "Rejected"),
    (ASHBY, "Thank you for the time", "Thank you for your interest in the AI role. The team has made the decision not "
     "to move forward with hiring for this role.", "Rejected"),
    ("no-reply@acme.com", "Update on AI Engineer role at Acme", "Thank you for applying to the AI Engineer role. "
     "Unfortunately, this role has been filled and is now closed.", "Rejected"),
    ("no-reply@acme.com", "Update from Acme", "Thank you for your interest in Acme. Unfortunately, we aren't moving "
     "forward at this time.", "Rejected"),
    ("support@hackerrankforwork.com", "Your HackerRank Coding Challenge Invitation",
     "We're excited to invite you to the next step: the HackerRank Coding Challenge assessment.", "Assessment"),
    (GH, "Interview with Acme", "Thanks for applying to Acme. Please use this link to schedule a call with our team.", "Interview"),
    (GH, "Your offer from Acme", "We are thrilled to offer you the ML Intern position.", "Offer"),
    ("hackers@hackerrankmail.com", "Prepare for your next interview", "Try mock interviews. Coding challenge!", None),
    ("news@nytimes.com", "The Morning", "Unfortunately, the parade was cancelled.", None),
])
def test_classify(sender, subject, body, want):
    assert classify(sender, subject, body) == want


def test_extract_company():
    assert extract_company(ASHBY, "Sunday's Hiring Team", "Thanks!") == "Sunday"
    assert extract_company("support@hackerrankforwork.com", "Everpure Recruiting", "Invite") == "Everpure"
    assert extract_company(GH, "", "Thank you for applying to DV Trading") == "DV Trading"
    assert extract_company(GH, "", "Update from Arc Boat Company on your SWE Intern application") == "Arc Boat Company"
    assert extract_company(GH, "", "Workshop | Software Engineer Intern") == "Workshop"
    assert extract_company("no-reply@figma.com", "", "An update") == "Figma"


def test_extract_role():
    assert extract_role("Thanks", "Thank you for applying for the Data Science Intern role.") == "Data Science Intern"
    assert extract_role("Thanks", "We received your application for *Robotics Intern, Agentic Robotics*, and we are "
                        "delighted") == "Robotics Intern, Agentic Robotics"
    assert extract_role("Workshop | Software Engineer Intern", "Hello") == "Software Engineer Intern"
    assert extract_role("Update from Waymo", "We receive a lot of interest.") == ""


def test_matching_is_careful():
    apps = [{"company": "Match Group", "role": "iOS Engineer Intern", "status": "Applied"},
            {"company": "Match Group", "role": "Android Engineer Intern", "status": "Applied"},
            {"company": "Simbe", "role": "Robot Software Engineer Intern", "status": "Applied"}]
    assert find_application("Match Group", "iOS Engineering Internship (Summer 2027)", apps) is apps[0]
    assert find_application("Match Group", "", apps) is None             # two open: don't guess
    assert find_application("Match Group", "Data Scientist Intern", apps) is None
    assert find_application("Simbe Robotics", "", apps) is apps[2]
    assert not same_company("Arc", "Arcade")


def test_resolve_company_uses_tracked_names():
    from tracker.email_rules import resolve_company
    apps = [{"company": "C3 AI"}, {"company": "Scale AI"}]
    assert resolve_company(GH, "", "Important information about your application",
                           "Thank you for your interest in C3 AI Ascend Internship Program", apps) == "C3 AI"
    assert resolve_company(GH, "", "Update on Your Application",
                           "Thank you for your interest in the Internship Program at HP IQ and more.", apps) == "HP IQ"
