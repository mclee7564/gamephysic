import streamlit as st

st.set_page_config(page_title='극지 기지', layout='wide', initial_sidebar_state='collapsed')
st.markdown('''<style>
.block-container{max-width:1100px;padding:3.5rem 1.5rem .5rem}
[data-testid="stVerticalBlock"]{gap:.55rem}
[data-testid="stMetric"]{background:#172632;border-radius:12px;padding:.55rem .8rem;color:#edf7ff}
@media(min-width:850px) and (min-height:620px){[data-testid="stMain"]{overflow:hidden}}
</style>''',unsafe_allow_html=True)


def initial():
    return dict(turn=0, fuel=78, temps=(22.,19.,17.), cold=0, status='운전 중', log='밸브와 발전기 출력을 조절한 뒤 시간을 진행하세요.')


def advance(s, power, valves, insulation):
    if s['status'] != '운전 중':
        return s
    t = s['turn'] + 1
    outside = -35 if 6 <= t <= 12 else -22
    cost = min(s['fuel'], power)
    a,b,c = s['temps']
    q1,q2 = (.011*v*max(0,a-x) for v,x in zip(valves,(b,c)))
    k = .13 if insulation else .26
    temps = (a + 5.8*cost-q1-q2-.18*(a-outside),
             b + (q1-k*(b-outside))/2,
             c + (q2-k*(c-outside))/2.5)
    cold = s['cold']+1 if temps[1]<14 or temps[2]<12 else 0
    status = '기지 동결' if cold >= 3 else ('한파 생존' if t == 18 else '운전 중')
    log = f'외기 {outside} °C · 연료 {cost} 사용 · 전달열: 숙소 {q1:.1f} / 온실 {q2:.1f}'
    return dict(turn=t,fuel=s['fuel']-cost,temps=temps,cold=cold,status=status,log=log)


if 'game' not in st.session_state:
    st.session_state.game = initial()

st.title('❄️ 극지 기지: 폐열을 연결하라')
st.caption('18턴 생존 · 6~12턴 한파 · 숙소 14 °C 또는 온실 12 °C 미만이 3턴 연속이면 실패')
left,right = st.columns([1,2],gap='medium')
with left:
    power = st.select_slider('발전기 출력 · 턴당 연료', [0,2,4,6,8], value=4)
    v1 = st.slider('숙소 밸브 개도율 (%)',0,100,45,5)
    v2 = st.slider('온실 밸브 개도율 (%)',0,100,55,5)
    insulated = st.checkbox('단열재 적용',value=True)
    if st.button('다음 턴 ▶',type='primary',use_container_width=True,disabled=st.session_state.game['status']!='운전 중'):
        st.session_state.game = advance(st.session_state.game,power,(v1,v2),insulated)
        st.rerun()
    if st.button('기지 초기화',use_container_width=True):
        st.session_state.game = initial()
        st.rerun()
with right:
    s = st.session_state.game
    st.subheader(f"{s['turn']:02d} / 18턴 · {s['status']}")
    for col,label,value in zip(st.columns(3),('발전기실','숙소','온실'),s['temps']):
        col.metric(label,f'{value:.1f} °C')
    st.write(f"**남은 연료 {s['fuel']} / 78**  ·  저온 경보 {s['cold']} / 3턴")
    st.progress(s['fuel']/78)
    st.info(s['log'])
    if s['status']=='한파 생존':
        st.success(f"성공! 남긴 연료: {s['fuel']}")
    elif s['status']=='기지 동결':
        st.error('최소 온도를 회복하지 못했습니다.')
