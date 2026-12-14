"""Streamlit presentation for the isolated longitudinal demonstration."""
import asyncio
from datetime import datetime
import html

import streamlit as st
from meko_client import meko_session
from settings import get_setting
import decision_evolution as de

LABELS = {'clinical_allergies':'Clinical allergy record','pharmacy_allergies':'Pharmacy allergy record',
          'medications':'Recorded medications','hba1c':'HbA1c (%)','administrative_note':'Administrative note'}


def pretty(value):
    if value is None:
        return 'Not documented'
    if isinstance(value,list):
        return ', '.join(map(str,value)) or 'None listed'
    return str(value)


def status(value):
    return str(value).replace('_',' ').capitalize()


def invoke(fn,*args):
    async def run():
        async with meko_session() as session:
            return await fn(session,*args)
    with st.spinner('Checking and saving review information…'):
        return asyncio.run(run())


def action(fn,*args):
    try:
        st.session_state.ev_last_action_error = False
        return invoke(fn,*args)
    except Exception as exc:
        # Show a useful diagnostic while redacting the owner credential.
        detail = str(exc).strip() or 'No additional error details were returned.'
        secret = get_setting('MEKO_API_KEY')
        if secret:
            detail = detail.replace(secret, '[REDACTED]')
        detail = detail[:350]
        st.session_state.ev_last_action_error = True
        st.error(f'Operation not completed ({type(exc).__name__}): {detail}')
        st.caption('If a remote write was attempted, reload the saved case before retrying it.')
        return None


def details(ref):
    st.caption('Artifact reference · clinical datapack')
    st.write('Artifact ID:',ref['artifact_id'])
    st.write('Conversation ID:',ref['conversation_id'])
    st.code(ref['content_hash'], language=None)


def open_saved_case(case_id):
    """Remember a known local reference and reload its verified remote history.

    A failed fetch never leaves an older case's view or handoff visible.
    No decision or clinical payload is stored in the browser URL.
    """
    st.session_state.ev_case = case_id
    st.session_state.ev_view = None
    st.session_state.ev_handoff = None
    st.session_state.ev_restore_attempt = case_id
    if st.query_params.get('case') != case_id:
        st.query_params['case'] = case_id
    st.session_state.ev_view = action(de.load_case, case_id)


def restore_saved_case(cases):
    """A fresh session attempts URL restoration once; writes are never replayed."""
    requested = st.query_params.get('case', '')
    if requested and requested not in cases:
        st.warning('This saved case is not available in the local reference index. Select another case below.')
        del st.query_params['case']
        return
    if (requested and not st.session_state.ev_case
            and st.session_state.get('ev_restore_attempt') != requested):
        open_saved_case(requested)


def render():
    st.markdown('<div class="mg-eyebrow">WORKSPACE / LONGITUDINAL INTELLIGENCE</div>',unsafe_allow_html=True)
    st.title('Decision evolution')
    st.markdown('''<div class="mg-hero"><div class="mg-eyebrow">EVIDENCE-AWARE MEMORY</div><h2>Remember the decision.<br>Recognize the change.</h2><p>Compare previous and current patient information, see which earlier reviews need attention and keep a record of what changed.</p></div>''',unsafe_allow_html=True)
    st.caption('Demo patient P010 · Changes are simulated. Original patient records are not changed. No treatment is authorized.')
    st.markdown('''<style>.ev-step{box-sizing:border-box;min-height:100px;padding:12px 14px;background:#F0FDFA;border:1px solid #CCFBF1;border-radius:14px;color:#0F766E;font-size:.96rem;font-weight:600}.ev-step span{display:block;color:#475569;font-weight:400;font-size:.86rem;margin-top:.3rem}</style>''',unsafe_allow_html=True)
    for col,(n,t) in zip(st.columns(4), [('01 · Baseline','Check patient records'),('02 · Review','Save the first review'),('03 · Change','Find reviews needing attention'),('04 · Handoff','Share a limited review summary')]):
        col.markdown(f'<div class="ev-step">{n}<span>{t}</span></div>',unsafe_allow_html=True)
    cases=action(de.load_index)
    if cases is None:
        if not st.session_state.get('ev_last_action_error', False):
            st.warning('The persistent Decision Evolution registry has not been migrated yet.')
            st.info('Do not start a new case. Run the one-time migration script from your original development computer to restore the saved cases.')
        return
    if 'ev_case' not in st.session_state: st.session_state.ev_case=None
    if 'ev_view' not in st.session_state: st.session_state.ev_view=None
    if 'ev_handoff' not in st.session_state: st.session_state.ev_handoff=None
    restore_saved_case(cases)
    ids=list(reversed(list(cases)))
    active=st.session_state.ev_case
    default=ids.index(active)+1 if active in ids else (1 if ids else 0)
    def case_label(k):
        if not k:
            return 'Select a saved case'
        item = cases[k]
        return (f'P010 · V{len(item["snapshots"])} · {len(item["reviews"])} saved reviews · '
                f'{item["created_at"][:19].replace("T", " ")} UTC · {k[:8]}')
    chosen=st.selectbox('Saved demonstration case', ['']+ids,index=default,format_func=case_label)
    st.caption('Load an existing case to continue its history. Starting a new case creates a separate V1 for the same patient.')
    a,b=st.columns(2)
    if b.button('Start new P010 case',type='primary',use_container_width=True):
        case=action(de.start_case)
        if case:
            open_saved_case(case)
            st.rerun()
    if a.button('Load saved case',use_container_width=True,disabled=not chosen):
        open_saved_case(chosen)
    case_id=st.session_state.ev_case
    view=st.session_state.ev_view
    if not case_id or not view:
        st.info('Open a saved case to restore its history, or start a new case. Saved reviews are not deleted by refreshing.'); return
    # Stale local index protection, even if another page/session made a change.
    if cases.get(case_id)!=view['index']:
        st.warning('The case changed since it was loaded. Reload before making any decisions.')
        if st.button('Reload active case',use_container_width=True):
            st.session_state.ev_view=action(de.load_case,case_id); st.rerun()
        return
    snaps,reviews=view['snapshots'],view['reviews']
    current=snaps[-1]; version=current['version']; last=reviews[-1] if reviews else None
    pending=not last or last['version']!=version
    st.divider()
    st.subheader('Current patient information · P010')
    c=st.columns(3); c[0].metric('Record version',f'V{version}'); c[1].metric('Saved reviews',len(reviews)); c[2].metric('Review state','Pending' if pending else 'Recorded')
    st.caption(f'Active case {case_id[:8]} · Loaded from verified Meko artifacts · {current["scenario"]}')
    with st.expander('Baseline source evidence and current version reference'):
        for source in current['source_artifacts']:
            st.write(source['filename']); st.code(source['content_hash'],language=None)
        details(view['index']['snapshots'][-1])
    if last:
        old=snaps[last['version']-1]
    else:
        old=current
    assessment=de.assess(old,current)
    changed=de.changed_fields(old['fields'],current['fields'])
    st.subheader('Patient record comparison')
    st.caption(f'Compared with last saved review V{last["version"]}' if last else 'Initial evidence; no prior review in this case.')
    st.dataframe([{'Patient information':LABELS[k],'Previous record':pretty(old['fields'][k]),'Current record':pretty(current['fields'][k]),'Change':'Changed' if k in changed else 'Unchanged'} for k in LABELS],hide_index=True,use_container_width=True)
    cols=st.columns(2)
    findings=de.snapshot_rules(current['fields'])
    for col,rule in zip(cols,de.DEPENDENCIES):
        with col:
            with st.container(border=True):
                st.subheader(rule)
                if not last: st.info('Initial review')
                elif assessment[rule]['status']=='REVALIDATION_REQUIRED': st.warning('Previous decision requires revalidation')
                else: st.success('Review inputs unchanged')
                st.write('Current review finding:',status(findings[rule]['status']))
                for f in findings[rule]['findings']: st.warning(f)
                st.caption('Information used: '+', '.join(LABELS[k] for k in de.DEPENDENCIES[rule]))
    st.caption('Dependency changes trigger review, not an automatic change in treatment. An unchanged dependency is not a clinical safety determination.')
    st.subheader('Review and evolve')
    if pending:
        choice=st.radio('Simulated reviewer action',de.REVIEW_OPTIONS,key=f'ev_choice_{case_id}_{version}')
        confirmed=st.checkbox('I confirm this is a synthetic review only; no medication change is authorized.',key=f'ev_confirm_{case_id}_{version}')
        if st.button(f'Save review for V{version}',type='primary',disabled=not confirmed,use_container_width=True):
            if action(de.save_review,case_id,choice):
                st.session_state.ev_view=action(de.load_case,case_id); st.session_state.ev_handoff=None; st.rerun()
    else:
        options=[]
        for s in de.SCENARIOS:
            try: de.apply_scenario(current['fields'],s); options.append(s)
            except ValueError: pass
        if options:
            choice=st.selectbox('Simulate new evidence',options,key=f'ev_scenario_{case_id}_{version}')
            st.caption('The new version is saved separately. The previous record is preserved.')
            if st.button('Create next evidence version',type='primary',use_container_width=True):
                if action(de.add_update,case_id,choice):
                    st.session_state.ev_view=action(de.load_case,case_id); st.session_state.ev_handoff=None; st.rerun()
        else: st.info('All three scenarios applied. Start another case to demonstrate a different sequence.')
    st.subheader('Decision timeline')
    for i,snap in enumerate(snaps):
        rr=next(((r,ref) for r,ref in zip(reviews,view['index']['reviews']) if r['version']==snap['version']),None)
        st.markdown(f'<div class="mg-timeline"><div class="date">VERSION {snap["version"]} · {html.escape(snap["scenario"])}</div><p>{html.escape(rr[0]["review"] if rr else "Awaiting simulated review")}</p></div>',unsafe_allow_html=True)
        if rr:
            r,ref=rr
            st.caption(f'Memory write: {status(ref["memory_status"])} · Meko trace: {status(ref["trace_status"])}. Memory recall is tested separately below.')
            if r['revalidation']:
                st.write('Dependencies affected at review:',', '.join(k for k,v in r['revalidation'].items() if v['status']=='REVALIDATION_REQUIRED') or 'None of the tracked dependencies')
            with st.expander(f'V{snap["version"]} · Decision provenance'):
                details(ref); st.write('Evidence fingerprint:'); st.code(r['snapshot_hash'],language=None)
                if r['parent_review_hash']: st.write('Prior decision fingerprint:'); st.code(r['parent_review_hash'],language=None)
    st.subheader('Share review securely')
    st.caption('Test whether a limited, verified review summary can be shared with the clinical role. The billing role is blocked. These are simulated roles.')
    recipient=st.radio('Recipient role',['Clinical agent','Billing agent'],horizontal=True,key='ev_recipient')
    if st.button('Test review sharing',disabled=not reviews,use_container_width=True):
        # Explicit expected denial is shown as success only when permission is actually raised.
        try:
            if recipient=='Billing agent':
                class NoNetwork:
                    async def call_tool(self,*args,**kwargs):
                        raise RuntimeError('Unexpected network request')
                result=asyncio.run(de.handoff(NoNetwork(),case_id,'billing'))
            else:
                result=invoke(de.handoff,case_id,'clinical')
            st.session_state.ev_handoff=(recipient,result)
        except PermissionError:
            st.session_state.ev_handoff=(recipient,{'status':'ACCESS_DENIED'})
        except Exception as err:
            st.session_state.ev_handoff=(recipient,{'status':'OPERATION_FAILED','message':type(err).__name__})
    result=st.session_state.ev_handoff
    if result and result[0]==recipient:
        data=result[1]
        if data['status']=='VERIFIED_HANDOFF':
            st.success('Matching review verified. Limited clinical summary shared.')
            st.table([{'Field':status(k),'Value':pretty(v)} for k,v in data.items() if k not in ('status','receiver_conversation')])
            with st.expander('Recipient conversation reference'): st.write(data['receiver_conversation'])
        elif data['status']=='ACCESS_DENIED': st.success('Access blocked. No review information was shared.')
        else: st.warning(data.get('message',status(data['status'])))
