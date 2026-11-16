import PageHeader from '../../components/common/PageHeader';
import { NavLink } from 'react-router-dom';
import React, { useEffect, useRef, useState } from 'react';
import automationService, { formatAutomationError } from '../../services/automationService';
import { useSocialAccounts } from '../../context/SocialAccountsContext';
import { useToast } from '../../context/ToastContext';
import { accountLabel } from '../../config/accountLabel';

const CATEGORIES = ['All Triggers', 'Growth & Leads', 'Auto-Moderation', 'Community Service', 'Brand Reputation'];

const TRIGGER_LABELS = {
  keyword_match: 'Keyword Match',
  spam_link_shield: 'Spam & Link Shield',
  ai_auto_reply: 'AI Auto-Reply',
  negative_sentiment: 'Negative Sentiment Escalation',
};

const ACTION_LABELS = {
  auto_reply: 'Auto Reply to Comment',
  auto_dm: 'Send Private DM',
  auto_reply_dm: 'Send Private DM + Public Reply',
  ai_auto_reply: 'AI Brand-Tone Auto Reply',
  hide_comment: 'Hide Comment on Meta',
  delete_comment: 'Delete Comment on Meta',
  flag_review: 'Notify & Escalate for Review',
};

const EMPTY_FORM = {
  name: '',
  account: 'all',
  category: 'Growth & Leads',
  trigger_type: 'keyword_match',
  trigger_keyword: '',
  action_type: 'auto_reply_dm',
  action_payload: '',
  auto_reply_enabled: false,
  rate_limit_per_hour: 20,
};

export default function WorkflowAutomation() {
  const { accounts } = useSocialAccounts();
  const { showToast } = useToast();

  const [rules, setRules] = useState([]);
  const [logs, setLogs] = useState([]);
  const [categoryFilter, setCategoryFilter] = useState('All Triggers');
  const [logStatusFilter, setLogStatusFilter] = useState('all');

  const [showModal, setShowModal] = useState(false);
  const [editingRuleId, setEditingRuleId] = useState(null);
  const [formState, setFormState] = useState(EMPTY_FORM);

  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [togglingId, setTogglingId] = useState(null);
  const [deletingId, setDeletingId] = useState(null);
  const [errorMsg, setErrorMsg] = useState('');
  const [reloadNonce, setReloadNonce] = useState(0);
  const requestIdRef = useRef(0);

  useEffect(() => {
    const reqId = ++requestIdRef.current;
    Promise.all([
      automationService.getRules(categoryFilter),
      automationService.getLogs({ status: logStatusFilter !== 'all' ? logStatusFilter : undefined }),
    ])
      .then(([rulesData, logsData]) => {
        if (reqId !== requestIdRef.current) return;
        setRules(Array.isArray(rulesData) ? rulesData : []);
        setLogs(Array.isArray(logsData) ? logsData : []);
        setErrorMsg('');
      })
      .catch((err) => {
        if (reqId !== requestIdRef.current) return;
        setErrorMsg(formatAutomationError(err, 'Unable to load automation rules & execution logs.'));
      })
      .finally(() => {
        if (reqId === requestIdRef.current) setLoading(false);
      });
    return () => {
      requestIdRef.current += 1;
    };
  }, [categoryFilter, logStatusFilter, reloadNonce]);

  const reloadData = () => {
    setLoading(true);
    setReloadNonce((n) => n + 1);
  };

  const toggleRule = async (rule) => {
    setTogglingId(rule.id);
    setErrorMsg('');
    try {
      const res = await automationService.toggleRule(rule.id);
      setRules((prev) =>
        prev.map((r) => (r.id === rule.id ? { ...r, is_active: res.is_active, status: res.status } : r))
      );
      showToast(res.message || `Rule updated.`, 'success');
    } catch (err) {
      const msg = formatAutomationError(err, 'Failed to toggle rule.');
      setErrorMsg(msg);
      showToast(msg, 'error');
    } finally {
      setTogglingId(null);
    }
  };

  const openCreateModal = () => {
    setEditingRuleId(null);
    setFormState(EMPTY_FORM);
    setShowModal(true);
  };

  const openEditModal = (rule) => {
    setEditingRuleId(rule.id);
    setFormState({
      name: rule.name || '',
      account: rule.account ? String(rule.account) : 'all',
      category: rule.category || 'Growth & Leads',
      trigger_type: rule.trigger_type || 'keyword_match',
      trigger_keyword: rule.trigger_keyword || (rule.keywords || []).join(', '),
      action_type: rule.action_type || 'auto_reply_dm',
      action_payload: rule.action_payload || '',
      auto_reply_enabled: Boolean(rule.auto_reply_enabled),
      rate_limit_per_hour: rule.rate_limit_per_hour || 20,
    });
    setShowModal(true);
  };

  const handleSaveRule = async (e) => {
    e.preventDefault();
    if (!formState.name.trim()) return;
    setSaving(true);
    setErrorMsg('');
    const payload = {
      name: formState.name.trim(),
      account: formState.account !== 'all' ? Number(formState.account) : null,
      category: formState.category,
      trigger_type: formState.trigger_type,
      trigger_keyword: formState.trigger_keyword.trim(),
      action_type: formState.action_type,
      action_payload: formState.action_payload.trim() || `${ACTION_LABELS[formState.action_type] || 'Automated action'}`,
      auto_reply_enabled: Boolean(formState.auto_reply_enabled || formState.action_type === 'ai_auto_reply'),
      rate_limit_per_hour: Number(formState.rate_limit_per_hour) || 20,
    };

    try {
      if (editingRuleId) {
        await automationService.updateRule(editingRuleId, payload);
        showToast('Automation rule updated.', 'success');
      } else {
        await automationService.createRule(payload);
        showToast('Automation rule deployed cleanly!', 'success');
      }
      setShowModal(false);
      reloadData();
    } catch (err) {
      const msg = formatAutomationError(err, 'Failed to save automation rule.');
      setErrorMsg(msg);
      showToast(msg, 'error');
    } finally {
      setSaving(false);
    }
  };

  const handleDeleteRule = async (rule) => {
    setDeletingId(rule.id);
    setErrorMsg('');
    try {
      await automationService.deleteRule(rule.id);
      showToast(`Deleted rule "${rule.name}".`, 'success');
      reloadData();
    } catch (err) {
      const msg = formatAutomationError(err, 'Failed to delete automation rule.');
      setErrorMsg(msg);
      showToast(msg, 'error');
    } finally {
      setDeletingId(null);
    }
  };

  return (
    <div className="flex flex-col w-full space-y-space-xl">
      <PageHeader compact
        title={<>Automation</>}
        subtitle={<>Auto-reply to comments, hide spam and flag negative comments, with safe hourly limits.</>}
        actions={
          <>
            <NavLink
              to="/auto-dm/new"
              className="inline-flex items-center gap-2 px-4 py-2.5 rounded-lg border border-primary/40 text-primary text-sm font-semibold hover:bg-primary/8 transition-colors"
              title="Comment a keyword → public reply → DM with a button → link"
            >
              <span className="material-symbols-outlined text-[18px]">quickreply</span>
              <span>Comment → DM flow</span>
            </NavLink>
            <button
              type="button"
              onClick={openCreateModal}
              className="inline-flex items-center gap-2 px-space-lg py-2.5 rounded-lg bg-primary-container text-on-primary font-label-md text-label-md font-semibold hover:bg-primary transition-all duration-150 shadow-sm"
            >
              <span className="material-symbols-outlined text-[18px]">add</span>
              <span>Create Automation Rule</span>
            </button>
          </>
        }
      />

      <NavLink to="/auto-dm" className="flex items-center gap-3 p-3.5 rounded-xl border border-primary/25 bg-primary/5 hover:bg-primary/8 transition-colors">
        <span className="w-9 h-9 rounded-lg bg-primary/12 text-primary flex items-center justify-center flex-shrink-0">
          <span className="material-symbols-outlined text-[20px]">quickreply</span>
        </span>
        <span className="flex-1 min-w-0">
          <span className="block text-sm font-semibold text-on-surface">Want to send a link when people comment “LINK”?</span>
          <span className="block text-xs text-on-surface-variant">Use Auto DM: it replies to the comment and sends a DM with a button, then the link.</span>
        </span>
        <span className="material-symbols-outlined text-primary">arrow_forward</span>
      </NavLink>

      {/* Category Pills */}
      <div className="flex flex-wrap items-center gap-1.5 bg-surface-container-low p-1 rounded-xl self-start">
        {CATEGORIES.map((cat) => (
          <button
            key={cat}
            type="button"
            onClick={() => {
              setLoading(true);
              setCategoryFilter(cat);
            }}
            className={`px-3 py-1.5 rounded-lg font-label-md text-label-md transition-colors ${
              categoryFilter === cat
                ? 'bg-surface-container-lowest text-primary font-bold shadow-xs'
                : 'text-on-surface-variant hover:text-on-surface'
            }`}
          >
            {cat}
          </button>
        ))}
      </div>

      {errorMsg && (
        <div className="p-3.5 rounded-xl bg-red-50 border border-red-200 text-red-800 font-label-md text-label-md flex items-center justify-between gap-2 shadow-xs">
          <div className="flex items-center gap-2">
            <span className="material-symbols-outlined text-[18px] text-red-600">error</span>
            <span>{errorMsg}</span>
          </div>
          <button type="button" onClick={reloadData} className="text-xs font-bold underline shrink-0">
            Retry
          </button>
        </div>
      )}

      {/* Rules List */}
      <div className="grid grid-cols-1 gap-space-md">
        {loading ? (
          [1, 2].map((k) => (
            <div key={k} className="bg-surface-container-lowest p-space-lg rounded-xl border border-outline-variant/30 animate-pulse space-y-2">
              <div className="h-4 w-1/4 bg-surface-container rounded" />
              <div className="h-5 w-1/2 bg-surface-container rounded" />
            </div>
          ))
        ) : rules.length === 0 ? (
          <div className="bg-surface-container-lowest p-8 rounded-xl border border-outline-variant/30 text-center space-y-2 text-on-surface-variant">
            <span className="material-symbols-outlined text-[36px] text-outline block">account_tree</span>
            <p className="font-label-md text-label-md font-bold text-on-surface">No automation rules configured yet</p>
            <p className="font-caption text-caption max-w-md mx-auto">
              Create a Keyword Match rule for instant DMs/replies or enable a Spam &amp; Link Shield to protect your accounts.
            </p>
          </div>
        ) : (
          rules.map((rule) => (
            <div
              key={rule.id}
              className="bg-surface-container-lowest p-space-lg rounded-xl border border-outline-variant/30 shadow-sm flex flex-col md:flex-row md:items-center justify-between gap-4"
            >
              <div className="space-y-1.5 max-w-2xl">
                <div className="flex items-center gap-2 flex-wrap">
                  <span className="px-2.5 py-0.5 rounded-full bg-surface-container text-on-surface font-label-sm text-label-sm font-semibold">
                    {rule.category}
                  </span>
                  <span className="px-2.5 py-0.5 rounded-full bg-primary-fixed text-on-primary-fixed-variant font-label-sm text-label-sm font-semibold">
                    {rule.account_handle || 'All Channels'}
                  </span>
                  <span className="font-caption text-caption text-tertiary font-bold flex items-center gap-1">
                    <span className="material-symbols-outlined text-[14px]">bolt</span>
                    {(rule.execution_count || 0).toLocaleString()} Triggers Executed
                  </span>
                  <span className="font-caption text-caption text-on-surface-variant">
                    Rate cap: {rule.rate_limit_per_hour}/hr
                  </span>
                  {rule.auto_reply_enabled && (
                    <span className="px-2 py-0.5 rounded-full bg-tertiary-fixed text-on-tertiary-fixed font-caption text-[11px] font-bold">
                      AI Auto-Reply ON
                    </span>
                  )}
                </div>

                <h3 className="font-headline-md text-headline-md text-on-surface font-bold">{rule.name}</h3>
                <div className="space-y-1 text-body-sm text-body-sm text-on-surface-variant">
                  <p>
                    <strong className="text-on-surface font-semibold">IF ({TRIGGER_LABELS[rule.trigger_type] || rule.trigger_type}):</strong>{' '}
                    {rule.trigger_keyword || (rule.auto_reply_enabled ? 'Any non-spam incoming comment' : 'Any matching event')}
                  </p>
                  <p>
                    <strong className="text-on-surface font-semibold">THEN ({ACTION_LABELS[rule.action_type] || rule.action_type}):</strong>{' '}
                    {rule.action_payload}
                  </p>
                </div>
              </div>

              {/* Actions + Toggle switch */}
              <div className="flex items-center gap-3 flex-shrink-0 self-end md:self-center">
                <button
                  type="button"
                  onClick={() => openEditModal(rule)}
                  className="p-2 rounded-lg text-on-surface-variant hover:text-primary hover:bg-surface-container-low"
                  title="Edit Rule"
                >
                  <span className="material-symbols-outlined text-[18px]">edit</span>
                </button>
                <button
                  type="button"
                  disabled={deletingId === rule.id}
                  onClick={() => handleDeleteRule(rule)}
                  className="p-2 rounded-lg text-on-surface-variant hover:text-error hover:bg-error-container/30 disabled:opacity-50"
                  title="Delete Rule"
                >
                  <span className="material-symbols-outlined text-[18px]">delete</span>
                </button>
                <span className="font-label-md text-label-md text-on-surface font-semibold">
                  {rule.is_active ? 'ACTIVE' : 'PAUSED'}
                </span>
                <button
                  type="button"
                  disabled={togglingId === rule.id}
                  onClick={() => toggleRule(rule)}
                  aria-label={`Toggle rule ${rule.name}`}
                  className={`relative inline-flex h-6 w-11 flex-shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors duration-200 ease-in-out focus:outline-none disabled:opacity-50 ${
                    rule.is_active ? 'bg-primary-container' : 'bg-outline-variant'
                  }`}
                >
                  <span
                    className={`pointer-events-none inline-block h-5 w-5 transform rounded-full bg-white shadow ring-0 transition duration-200 ease-in-out ${
                      rule.is_active ? 'translate-x-5' : 'translate-x-0'
                    }`}
                  />
                </button>
              </div>
            </div>
          ))
        )}
      </div>

      {/* Real Execution Logs (AutomationLog) */}
      <div className="bg-surface-container-lowest p-space-lg rounded-xl border border-outline-variant/30 shadow-sm space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
          <div>
            <h2 className="font-headline-md text-headline-md text-on-surface font-bold">
              Automation Execution Logs ({logs.length})
            </h2>
            <p className="font-caption text-caption text-on-surface-variant">
              Audit trail of keyword DMs, auto-replies, spam shield actions, and rate-limit blocks
            </p>
          </div>
          <div className="flex items-center gap-2">
            <select
              value={logStatusFilter}
              onChange={(e) => {
                setLoading(true);
                setLogStatusFilter(e.target.value);
              }}
              aria-label="Filter automation logs by status"
              className="px-3 py-1.5 rounded-lg bg-surface-container-low border border-outline-variant/30 text-xs font-semibold text-on-surface"
            >
              <option value="all">All Statuses</option>
              <option value="success">Success</option>
              <option value="rate_limited">Rate Limited</option>
              <option value="failed">Failed</option>
            </select>
            <button
              type="button"
              onClick={reloadData}
              className="px-3 py-1.5 rounded-lg border border-outline-variant/30 text-xs font-semibold text-on-surface hover:bg-surface-container-low"
            >
              Refresh Logs
            </button>
          </div>
        </div>

        {logs.length === 0 ? (
          <p className="font-body-sm text-body-sm text-on-surface-variant bg-surface-container-low/40 p-4 rounded-xl">
            No automation runs recorded yet.
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-body-sm text-body-sm">
              <thead>
                <tr className="border-b border-outline-variant/20 text-caption font-caption text-outline uppercase">
                  <th className="py-2 pr-4">Rule</th>
                  <th className="py-2 pr-4">Account</th>
                  <th className="py-2 pr-4">Action</th>
                  <th className="py-2 pr-4">Status</th>
                  <th className="py-2 pr-4">Details</th>
                  <th className="py-2">Executed</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-outline-variant/15">
                {logs.map((log) => (
                  <tr key={log.id}>
                    <td className="py-2.5 pr-4 font-semibold text-on-surface">{log.rule_name}</td>
                    <td className="py-2.5 pr-4 text-on-surface-variant">{log.account_handle || '—'}</td>
                    <td className="py-2.5 pr-4 text-on-surface-variant">{log.action_taken}</td>
                    <td className="py-2.5 pr-4">
                      <span
                        className={`px-2 py-0.5 rounded-full font-caption text-[11px] font-bold uppercase ${
                          log.status === 'success'
                            ? 'bg-tertiary-fixed text-on-tertiary-fixed'
                            : log.status === 'rate_limited'
                            ? 'bg-amber-100 text-amber-800'
                            : 'bg-error-container text-on-error-container'
                        }`}
                      >
                        {log.status}
                      </span>
                    </td>
                    <td className="py-2.5 pr-4 text-on-surface-variant max-w-xs truncate">{log.details || log.comment_excerpt}</td>
                    <td className="py-2.5 text-caption font-caption text-on-surface-variant whitespace-nowrap">
                      {new Date(log.executed_at).toLocaleString()}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Create / Edit Rule Modal */}
      {showModal && (
        <div className="fixed inset-0 bg-black/50 backdrop-blur-xs z-50 flex items-center justify-center p-4">
          <div className="bg-surface-container-lowest w-full max-w-lg rounded-xl border border-outline-variant/30 shadow-xl p-6 space-y-4 max-h-[90vh] overflow-y-auto">
            <div className="flex items-center justify-between border-b border-outline-variant/20 pb-3">
              <h3 className="font-headline-md text-headline-md text-on-surface font-bold">
                {editingRuleId ? 'Edit Automation Rule' : 'New Automation Rule'}
              </h3>
              <button type="button" onClick={() => setShowModal(false)} className="p-1 text-on-surface-variant hover:text-on-surface">
                <span className="material-symbols-outlined text-[20px]">close</span>
              </button>
            </div>

            <form onSubmit={handleSaveRule} className="space-y-4">
              <div>
                <label className="block font-label-md text-label-md text-on-surface font-semibold mb-1">
                  Rule Name
                </label>
                <input
                  type="text"
                  required
                  placeholder="e.g. Viral Keyword DM Handler"
                  value={formState.name}
                  onChange={(e) => setFormState({ ...formState, name: e.target.value })}
                  className="w-full p-2.5 rounded-lg border border-outline-variant/30 bg-surface-container-lowest font-body-sm text-body-sm focus:outline-none focus:border-primary"
                />
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="block font-label-md text-label-md text-on-surface font-semibold mb-1">
                    Target Account
                  </label>
                  <select
                    value={formState.account}
                    onChange={(e) => setFormState({ ...formState, account: e.target.value })}
                    className="w-full p-2.5 rounded-lg border border-outline-variant/30 bg-surface-container-lowest font-body-sm text-body-sm"
                  >
                    <option value="all">All Connected Channels</option>
                    {accounts.map((acc) => (
                      <option key={acc.id} value={String(acc.id)}>
                        {accountLabel(acc)} ({acc.platform})
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="block font-label-md text-label-md text-on-surface font-semibold mb-1">
                    Category
                  </label>
                  <select
                    value={formState.category}
                    onChange={(e) => setFormState({ ...formState, category: e.target.value })}
                    className="w-full p-2.5 rounded-lg border border-outline-variant/30 bg-surface-container-lowest font-body-sm text-body-sm"
                  >
                    {CATEGORIES.filter((c) => c !== 'All Triggers').map((cat) => (
                      <option key={cat} value={cat}>{cat}</option>
                    ))}
                  </select>
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="block font-label-md text-label-md text-on-surface font-semibold mb-1">
                    Trigger Type
                  </label>
                  <select
                    value={formState.trigger_type}
                    onChange={(e) => setFormState({ ...formState, trigger_type: e.target.value })}
                    className="w-full p-2.5 rounded-lg border border-outline-variant/30 bg-surface-container-lowest font-body-sm text-body-sm"
                  >
                    {Object.entries(TRIGGER_LABELS).map(([k, label]) => (
                      <option key={k} value={k}>{label}</option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="block font-label-md text-label-md text-on-surface font-semibold mb-1">
                    Action Type
                  </label>
                  <select
                    value={formState.action_type}
                    onChange={(e) => setFormState({ ...formState, action_type: e.target.value })}
                    className="w-full p-2.5 rounded-lg border border-outline-variant/30 bg-surface-container-lowest font-body-sm text-body-sm"
                  >
                    {Object.entries(ACTION_LABELS).map(([k, label]) => (
                      <option key={k} value={k}>{label}</option>
                    ))}
                  </select>
                </div>
              </div>

              <div>
                <label className="block font-label-md text-label-md text-on-surface font-semibold mb-1">
                  Keywords (comma-separated)
                </label>
                <input
                  type="text"
                  required={formState.trigger_type !== 'ai_auto_reply'}
                  placeholder="e.g. TEMPLATE, GUIDE, PRICING (or t.me, crypto for Shield)"
                  value={formState.trigger_keyword}
                  onChange={(e) => setFormState({ ...formState, trigger_keyword: e.target.value })}
                  className="w-full p-2.5 rounded-lg border border-outline-variant/30 bg-surface-container-lowest font-body-sm text-body-sm focus:outline-none focus:border-primary"
                />
              </div>

              <div>
                <label className="block font-label-md text-label-md text-on-surface font-semibold mb-1">
                  Action Message / Moderation Note
                </label>
                <textarea
                  rows={3}
                  required={formState.action_type !== 'ai_auto_reply' && !formState.auto_reply_enabled}
                  placeholder="e.g. Sent your link, {author}! Check your DM inbox."
                  value={formState.action_payload}
                  onChange={(e) => setFormState({ ...formState, action_payload: e.target.value })}
                  className="w-full p-2.5 rounded-lg border border-outline-variant/30 bg-surface-container-lowest font-body-sm text-body-sm focus:outline-none focus:border-primary"
                />
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 items-center">
                <div>
                  <label className="block font-label-md text-label-md text-on-surface font-semibold mb-1">
                    Rate Limit (actions / hour / account)
                  </label>
                  <input
                    type="number"
                    min={1}
                    max={500}
                    value={formState.rate_limit_per_hour}
                    onChange={(e) => setFormState({ ...formState, rate_limit_per_hour: e.target.value })}
                    className="w-full p-2.5 rounded-lg border border-outline-variant/30 bg-surface-container-lowest font-body-sm text-body-sm"
                  />
                </div>

                <label className="flex items-center gap-2 pt-4 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={formState.auto_reply_enabled}
                    onChange={(e) => setFormState({ ...formState, auto_reply_enabled: e.target.checked })}
                    className="rounded border-outline-variant"
                  />
                  <span className="font-label-sm text-label-sm text-on-surface font-semibold">
                    Enable AI Brand-Tone Auto-Reply
                  </span>
                </label>
              </div>

              <div className="pt-2 flex items-center justify-end gap-3">
                <button
                  type="button"
                  onClick={() => setShowModal(false)}
                  className="px-4 py-2 rounded-lg border border-outline-variant/30 text-on-surface font-label-md text-label-md"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={saving}
                  className="px-5 py-2 rounded-lg bg-primary-container text-on-primary font-label-md text-label-md font-semibold hover:bg-primary shadow-sm disabled:opacity-60"
                >
                  {saving ? 'Saving...' : editingRuleId ? 'Save Changes' : 'Create & Activate'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
