
import { useState } from 'react';
import axios from 'axios';
import ReactMarkdown from 'react-markdown';

import {
  startAgentWorkflow,
  resumeAgentWorkflow
} from '../../services/api';

import '../../styles/AgentWorkflowPanel.css';

const API_BASE_URL = 'http://127.0.0.1:8000';

function AgentWorkflowPanel({ complaintId }) {
  const [actorRole, setActorRole] = useState('analyst');
  const [workflowResult, setWorkflowResult] = useState(null);
  const [rationale, setRationale] = useState('');
  const [revisionText, setRevisionText] = useState('');
  const [revisionRationale, setRevisionRationale] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [decisionFeedback, setDecisionFeedback] = useState('');

  const actorId = `${actorRole}-demo-001`;

  const pendingReview = workflowResult?.__interrupt__?.[0]?.value;

  const reviewRole =
    pendingReview?.stage === 'supervisor_review'
      ? 'supervisor'
      : 'analyst';

  const reviewActorId = `${reviewRole}-demo-001`;

  const isAnalystRevision =
    pendingReview?.stage === 'analyst_revision';

  const isHumanReview =
    pendingReview &&
    (pendingReview.stage === 'analyst_review' ||
      pendingReview.stage === 'supervisor_review');

  const formattedInvestigation = workflowResult?.investigation
    ?.replaceAll(String.raw`\n`, '\n\n')
    .replace(/•\s*/g, '- ');

  const formatStatus = (status) =>
    status
      ? status.replaceAll('_', ' ').toLowerCase().replace(/\b\w/g, (char) => char.toUpperCase())
      : 'Not available';

  const handleStartWorkflow = async () => {
    const numericComplaintId = Number(complaintId);

    if (!Number.isInteger(numericComplaintId) || numericComplaintId <= 0) {
      setError(
        'Invalid complaint ID. Please return to the dashboard and select a complaint again.'
      );
      return;
    }

    setLoading(true);
    setError('');
    setDecisionFeedback('');
    setWorkflowResult(null);

    try {
      const result = await startAgentWorkflow(
        { complaint_id: numericComplaintId },
        actorId,
        actorRole
      );

      console.log('FULL WORKFLOW RESPONSE:', result);
      console.log('GUARD REPORT:', result.guard_report);
      console.log(
        'POLICY VALIDATION:',
        result.guard_report?.policy_validation
      );

      setWorkflowResult(result);
    } catch (err) {
      console.error('Workflow error:', err);
      console.error('Backend response:', err.response?.data);

      setError(
        err.response?.data?.detail ||
          err.response?.data?.message ||
          'Unable to start the agent workflow.'
      );
    } finally {
      setLoading(false);
    }
  };

  const handleResumeWorkflow = async (decision) => {
    if (!workflowResult?.thread_id) {
      setError('Missing workflow thread ID.');
      return;
    }

    if (!rationale.trim()) {
      setError('Please enter a review rationale before submitting.');
      return;
    }

    setLoading(true);
    setError('');
    setDecisionFeedback('');

    try {
      const result = await resumeAgentWorkflow(
        workflowResult.thread_id,
        decision,
        rationale,
        reviewActorId,
        reviewRole
      );

      console.log('RESUMED WORKFLOW RESPONSE:', result);

      const normalizedDecision = decision.toLowerCase();

      if (normalizedDecision === 'approve') {
        setDecisionFeedback(
          'Supervisor approval submitted. The workflow has been updated. Approval of this draft does not automatically mean the customer complaint is resolved.'
        );
      } else if (normalizedDecision === 'reject') {
        setDecisionFeedback(
          'Revision request submitted. The analyst must update the recommendation before it returns to the supervisor.'
        );
      } else if (normalizedDecision === 'escalate') {
        setDecisionFeedback(
          'The complaint has been submitted for supervisor escalation.'
        );
      } else {
        setDecisionFeedback(
          `${decision.charAt(0).toUpperCase() + decision.slice(1)} submitted successfully.`
        );
      }

      setWorkflowResult(result);
      setRationale('');

      const nextInterrupt = result?.__interrupt__?.[0]?.value;

      if (nextInterrupt?.stage === 'analyst_revision') {
        setRevisionText(nextInterrupt.current_recommendation || '');
        setRevisionRationale('');
      }
    } catch (err) {
      console.error('Resume workflow error:', err);
      console.error('Backend response:', err.response?.data);

      setError(
        err.response?.data?.detail ||
          err.response?.data?.message ||
          'Unable to resume the agent workflow.'
      );
    } finally {
      setLoading(false);
    }
  };

  const handleSubmitRevision = async () => {
    if (!workflowResult?.thread_id) {
      setError('Missing workflow thread ID.');
      return;
    }

    if (!revisionText.trim()) {
      setError('Please enter a revised recommendation.');
      return;
    }

    setLoading(true);
    setError('');
    setDecisionFeedback('');

    try {
      const response = await axios.post(
        `${API_BASE_URL}/agent/workflows/${encodeURIComponent(
          workflowResult.thread_id
        )}/revise`,
        {
          revised_recommendation: revisionText.trim(),
          rationale: revisionRationale.trim()
        },
        {
          headers: {
            'Content-Type': 'application/json',
            'X-Actor-ID': actorId,
            'X-Actor-Role': actorRole
          }
        }
      );

      const result = response.data;

      console.log('ANALYST REVISION RESPONSE:', result);

      setWorkflowResult(result);
      setRevisionText('');
      setRevisionRationale('');

      const nextInterrupt = result?.__interrupt__?.[0]?.value;

      if (nextInterrupt?.stage === 'supervisor_review') {
        setDecisionFeedback(
          'Your revised recommendation was saved and returned to the supervisor for another review.'
        );
      } else {
        setDecisionFeedback(
          'Your revision was submitted. Check the workflow status below.'
        );
      }
    } catch (err) {
      console.error('Revision submission error:', err);
      console.error('Backend response:', err.response?.data);

      setError(
        err.response?.data?.detail ||
          err.response?.data?.message ||
          'Unable to submit the revised recommendation.'
      );
    } finally {
      setLoading(false);
    }
  };

  const handleStartAnother = () => {
    setWorkflowResult(null);
    setRationale('');
    setRevisionText('');
    setRevisionRationale('');
    setError('');
    setDecisionFeedback('');
  };

  const getDecisionClass = (decision) => {
    const normalizedDecision = decision.toLowerCase();

    if (normalizedDecision === 'approve') return 'workflow-btn-approve';
    if (normalizedDecision === 'reject') return 'workflow-btn-revise';
    if (normalizedDecision === 'escalate') return 'workflow-btn-escalate';

    return 'workflow-btn-secondary';
  };

  const getDecisionLabel = (decision) => {
    if (
      reviewRole === 'supervisor' &&
      decision.toLowerCase() === 'reject'
    ) {
      return 'Request Revisions';
    }

    return decision.charAt(0).toUpperCase() + decision.slice(1);
  };

  return (
    <section className="ai-workflow">
      <div className="ai-workflow-header">
        <div className="ai-workflow-header-icon">AI</div>

        <div className="ai-workflow-header-copy">
          <h2>AI Resolution Workflow</h2>
          <p>Investigate, review, and manage complaint resolutions.</p>
        </div>

        <span className="ai-workflow-header-tag">ASSISTED REVIEW</span>
      </div>

      <div className="ai-workflow-body">
        <div className="workflow-setup">
          <div className="workflow-setup-copy">
            <h3>Workflow Controls</h3>
            <p>Select the demo role responsible for starting the workflow.</p>
          </div>

          <div className="workflow-role-control">
            <label htmlFor="demo-user-role">Demo user role</label>
            <select
              id="demo-user-role"
              value={actorRole}
              onChange={(e) => setActorRole(e.target.value)}
              disabled={loading || Boolean(workflowResult)}
            >
              <option value="analyst">Analyst</option>
              <option value="supervisor">Supervisor</option>
            </select>
          </div>
        </div>

        {!workflowResult && !loading && (
          <div className="workflow-start-area">
            <button
              type="button"
              className="workflow-btn workflow-btn-primary"
              onClick={handleStartWorkflow}
            >
              <span>Start Investigation</span>
              <span aria-hidden="true">→</span>
            </button>
            <p>The AI agents will review the complaint and prepare findings.</p>
          </div>
        )}

        {error && (
          <div className="workflow-alert workflow-alert-error" role="alert">
            <strong>Something went wrong</strong>
            <p>{error}</p>
          </div>
        )}

        {loading && (
          <div className="workflow-loading">
            <span className="workflow-spinner" />
            <h3>Workflow in progress</h3>
            <p>Please wait while the workflow processes your request.</p>
            <div className="workflow-loading-track">
              <span />
            </div>
          </div>
        )}

        {workflowResult && (
          <div className="workflow-results">
            <div className="workflow-results-heading">
              <div>
                <span className="workflow-section-eyebrow">WORKFLOW SUMMARY</span>
                <h3>Investigation Results</h3>
              </div>
              <span className="workflow-status-pill">
                {formatStatus(workflowResult.status)}
              </span>
            </div>

            <div className="workflow-metadata">
              <div>
                <span>Complaint</span>
                <strong>#{workflowResult.complaint_id}</strong>
              </div>
              <div>
                <span>Current status</span>
                <strong>{formatStatus(workflowResult.status)}</strong>
              </div>
              <div className="workflow-thread">
                <span>Workflow thread</span>
                <strong title={workflowResult.thread_id}>
                  {workflowResult.thread_id}
                </strong>
              </div>
            </div>

            {decisionFeedback && (
              <div className="workflow-alert workflow-alert-info" role="status">
                <strong>Workflow update</strong>
                <p>{decisionFeedback}</p>
              </div>
            )}

            {workflowResult.investigation && (
              <section className="workflow-section workflow-investigation">
                <div className="workflow-section-heading">
                  <span className="workflow-section-icon">01</span>
                  <div>
                    <h4>Investigation Findings</h4>
                    <p>Evidence and information collected by the Investigator.</p>
                  </div>
                </div>

                <div className="investigation-report">
                  <ReactMarkdown>
                    {formattedInvestigation}
                  </ReactMarkdown>
                </div>
              </section>
            )}

            {workflowResult.guard_report && (
              <section className="workflow-section workflow-guard">
                <div className="workflow-section-heading">
                  <span className="workflow-section-icon">02</span>
                  <div>
                    <h4>Guard Review</h4>
                    <p>Automated validation of the proposed resolution.</p>
                  </div>
                  <span
                    className={`workflow-result-badge ${
                      workflowResult.guard_report.guard_passed
                        ? 'workflow-result-pass'
                        : 'workflow-result-fail'
                    }`}
                  >
                    {workflowResult.guard_report.guard_passed
                      ? 'Passed'
                      : 'Needs attention'}
                  </span>
                </div>

                <p className="workflow-guard-summary">
                  {workflowResult.guard_report.summary}
                </p>

                {workflowResult.guard_report.policy_validation && (
                  <div className="workflow-policy">
                    <h5>Policy Selection Validation</h5>

                    <div className="workflow-policy-grid">
                      <div>
                        <span>Retrieved policies</span>
                        <strong>
                          {workflowResult.guard_report.policy_validation.retrieved_policy_count}
                        </strong>
                      </div>
                      <div>
                        <span>Selected policies</span>
                        <strong>
                          {workflowResult.guard_report.policy_validation.selected_policy_count}
                        </strong>
                      </div>
                      <div>
                        <span>Relevance reasons validated</span>
                        <strong>
                          {workflowResult.guard_report.policy_validation.relevance_reasons_validated
                            ? 'Yes'
                            : 'No'}
                        </strong>
                      </div>
                      <div>
                        <span>All selected policies found</span>
                        <strong>
                          {workflowResult.guard_report.policy_validation.all_selected_ids_found
                            ? 'Yes'
                            : 'No'}
                        </strong>
                      </div>
                    </div>

                    <div className="workflow-policy-ids">
                      <span>Selected policy IDs</span>
                      <strong>
                        {workflowResult.guard_report.policy_validation.selected_policy_source_ids?.join(', ') || 'None'}
                      </strong>
                    </div>
                  </div>
                )}

                {workflowResult.guard_report.recommendations?.length > 0 && (
                  <div className="workflow-recommendations">
                    <h5>Guard Recommendations</h5>
                    <ul>
                      {workflowResult.guard_report.recommendations.map(
                        (item, index) => (
                          <li key={`${index}-${item}`}>{item}</li>
                        )
                      )}
                    </ul>
                  </div>
                )}
              </section>
            )}

            {workflowResult.recommendation && (
              <section className="workflow-section workflow-agent-recommendation">
                <div className="workflow-section-heading">
                  <span className="workflow-section-icon">03</span>
                  <div>
                    <h4>Agent Recommendation</h4>
                    <p>Proposed resolution for human review.</p>
                  </div>
                </div>
                <p>{workflowResult.recommendation}</p>
              </section>
            )}

            {isAnalystRevision && (
              <section className="workflow-action-panel workflow-revision-panel">
                <div className="workflow-action-heading">
                  <div>
                    <span className="workflow-section-eyebrow">ANALYST ACTION</span>
                    <h4>Revision Required</h4>
                  </div>
                  <span className="workflow-action-badge workflow-badge-warning">
                    Revision requested
                  </span>
                </div>

                <p>{pendingReview.message}</p>

                <div className="workflow-feedback-box">
                  <div>
                    <span>Assigned role</span>
                    <strong>Analyst</strong>
                  </div>
                  <div>
                    <span>Revision number</span>
                    <strong>{(pendingReview.revision_count || 0) + 1}</strong>
                  </div>
                  <div className="workflow-feedback-full">
                    <span>Supervisor feedback</span>
                    <p>
                      {pendingReview.revision_rationale ||
                        'No additional rationale provided.'}
                    </p>
                  </div>
                </div>

                <div className="workflow-field">
                  <label>Previous recommendation</label>
                  <div className="workflow-readonly">
                    {pendingReview.current_recommendation ||
                      'No previous recommendation available.'}
                  </div>
                </div>

                <div className="workflow-field">
                  <label htmlFor="revised-recommendation">
                    Revised recommendation
                  </label>
                  <textarea
                    id="revised-recommendation"
                    rows="5"
                    value={revisionText}
                    onChange={(e) => setRevisionText(e.target.value)}
                    placeholder="Update the recommendation based on the supervisor's feedback..."
                    disabled={loading}
                  />
                </div>

                <div className="workflow-field">
                  <label htmlFor="revision-rationale">
                    Revision explanation
                  </label>
                  <textarea
                    id="revision-rationale"
                    rows="3"
                    value={revisionRationale}
                    onChange={(e) => setRevisionRationale(e.target.value)}
                    placeholder="Explain what you changed..."
                    disabled={loading}
                  />
                </div>

                <div className="workflow-action-footer">
                  <button
                    type="button"
                    className="workflow-btn workflow-btn-primary"
                    onClick={handleSubmitRevision}
                    disabled={loading || !revisionText.trim()}
                  >
                    {loading ? 'Submitting revision...' : 'Submit Revised Recommendation'}
                  </button>
                </div>
              </section>
            )}

            {isHumanReview && (
              <section className="workflow-action-panel workflow-review-panel">
                <div className="workflow-action-heading">
                  <div>
                    <span className="workflow-section-eyebrow">HUMAN DECISION</span>
                    <h4>Review Required</h4>
                  </div>
                  <span className="workflow-action-badge workflow-badge-warning">
                    Pending review
                  </span>
                </div>

                <p>{pendingReview.message}</p>

                <div className="workflow-review-assignment">
                  <div>
                    <span>Review stage</span>
                    <strong>
                      {pendingReview.stage === 'supervisor_review'
                        ? 'Supervisor Review'
                        : 'Analyst Review'}
                    </strong>
                  </div>
                  <div>
                    <span>Assigned reviewer</span>
                    <strong>
                      {reviewRole.charAt(0).toUpperCase() + reviewRole.slice(1)}
                    </strong>
                  </div>
                </div>

                <div className="workflow-checklist">
                  <h5>Review Checklist</h5>
                  <ul>
                    <li>Review the investigation findings.</li>
                    <li>Verify the available customer and account evidence.</li>
                    <li>Consider outstanding transaction evidence.</li>
                    <li>Confirm applicable policy before deciding on resolution.</li>
                  </ul>
                </div>

                <div className="workflow-field">
                  <label htmlFor="review-rationale">Review rationale</label>
                  <textarea
                    id="review-rationale"
                    rows="4"
                    value={rationale}
                    onChange={(e) => setRationale(e.target.value)}
                    placeholder="Explain the reasoning behind your decision..."
                    disabled={loading}
                  />
                  <small>
                    A rationale is required before submitting a decision.
                  </small>
                </div>

                <div className="workflow-decision-area">
                  <h5>Available Decisions</h5>
                  <div className="workflow-decision-buttons">
                    {pendingReview.allowed_decisions?.map((decision) => (
                      <button
                        type="button"
                        key={decision}
                        className={`workflow-btn ${getDecisionClass(decision)}`}
                        onClick={() => handleResumeWorkflow(decision)}
                        disabled={loading || !rationale.trim()}
                      >
                        {loading ? 'Submitting...' : getDecisionLabel(decision)}
                      </button>
                    ))}
                  </div>

                  {!rationale.trim() && (
                    <small>
                      Enter a review rationale to enable the decision buttons.
                    </small>
                  )}
                </div>
              </section>
            )}

            {!pendingReview && workflowResult.status && (
              <div className="workflow-alert workflow-alert-success">
                <strong>Workflow response received</strong>
                <p>{formatStatus(workflowResult.status)}</p>
              </div>
            )}

            <div className="workflow-reset-area">
              <button
                type="button"
                className="workflow-btn workflow-btn-outline"
                onClick={handleStartAnother}
                disabled={loading}
              >
                Start Another Investigation
              </button>
            </div>
          </div>
        )}
      </div>
    </section>
  );
}

export default AgentWorkflowPanel;
