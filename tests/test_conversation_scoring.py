from ln_monitor.models.linkedin_conversation_brief import (
    LinkedInConversationCandidate,
    LinkedInConversationFeedback,
    LinkedInConversationFeedbackEntry,
)
from ln_monitor.services.linkedin_conversation_brief_service import normalize_url, score_candidate


def test_normalize_url_strips_www_query_and_fragment() -> None:
    assert (
        normalize_url("https://www.linkedin.com/posts/example_activity-123?trk=feed#comments")
        == "https://linkedin.com/posts/example_activity-123"
    )


def test_score_candidate_includes_individual_linkedin_pain() -> None:
    feedback = LinkedInConversationFeedback(
        examples=[],
        positive_terms=["investor database", "manual filtering"],
        negative_terms=[],
    )
    candidate = LinkedInConversationCandidate(
        monitor_id="mon_123",
        event_id="evt_123",
        source_url="https://www.linkedin.com/posts/jane-smith_investor-database-activity-123",
        title="Jane Smith's post",
        person_or_company="Jane Smith",
        role_or_segment="Placement agent",
        conversation_summary="A placement agent describes stale investor database pain.",
        pain_signal="Manual filtering makes it hard to route the right deal quickly.",
        raw_relevance_score=0.95,
    )

    scored = score_candidate(candidate, feedback, min_score=82)

    assert scored.include_in_brief
    assert scored.quality_score >= 82
    assert "linkedin_post" in scored.positive_signals


def test_score_candidate_rejects_feedback_url() -> None:
    rejected_url = "https://linkedin.com/posts/vendor_demo-activity-456"
    feedback = LinkedInConversationFeedback(
        examples=[
            LinkedInConversationFeedbackEntry(
                url=rejected_url,
                label="rejected",
                reason="Vendor CTA.",
            )
        ],
        positive_terms=["investor database"],
        negative_terms=[],
    )
    candidate = LinkedInConversationCandidate(
        monitor_id="mon_123",
        event_id="evt_456",
        source_url="https://www.linkedin.com/posts/vendor_demo-activity-456?trk=feed",
        title="Vendor post",
        person_or_company="Vendor Inc",
        conversation_summary="Vendor discusses investor database software.",
        pain_signal="Investor database.",
    )

    scored = score_candidate(candidate, feedback, min_score=82)

    assert not scored.include_in_brief
    assert scored.feedback_label == "rejected"
    assert "feedback_rejected" in scored.rejection_reasons
