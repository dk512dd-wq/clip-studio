import sys,subprocess
# usage: sfx.py vid "t:name,t:name"
S='/mnt/user-data/outputs/sounds/'; vol={'sad_violin':0.3,'ding':0.5,'windows_error':0.5,'emotional_damage':0.55,'anime_wow':0.45,'dun_dun_dun':0.45,'spannung':0.5,'huh_cat':0.6,'grillen':0.4,'metal_pipe':0.45,'taco_bell':0.45,'spongebob_fail':0.45,'mission_failed':0.5,'gta_wasted':0.45,'kamera':0.5,'lacher':0.35,'tippen':0.35,'whoosh':0.45,'vine_boom':0.55,'faaah_lang':0.45,'bruh':0.5,'piep':0.5}
v=sys.argv[1]; ev=[(float(a),b) for a,b in (x.split(':') for x in sys.argv[2].split(','))]
cmd=['ffmpeg','-v','error','-y','-i',f'/home/claude/gta-engine-repo2/out/{v}/{v}.mp4']; f=[]
for i,(t,n) in enumerate(ev,1):
    cmd+=(['-t','1.8'] if n=='tippen' else [])+['-i',S+n+'.mp3']
    fade=',afade=t=out:st=1.4:d=0.4' if n=='tippen' else (',atrim=0:4.3,afade=t=out:st=3.6:d=0.7' if n=='sad_violin' else (',atrim=0:3,afade=t=out:st=2.4:d=0.6' if n in ('dun_dun_dun','gta_wasted') else ''))
    ms=int(t*1000); f.append(f'[{i}]volume={vol[n]}{fade},adelay={ms}|{ms}[a{i}]')
f.append(''.join(['[0:a]']+[f'[a{i}]' for i in range(1,len(ev)+1)])+f'amix=inputs={len(ev)+1}:normalize=0:duration=first,alimiter=limit=0.95[o]')
cmd+=['-filter_complex',';'.join(f),'-map','0:v','-map','[o]','-c:v','copy','-c:a','aac','-b:a','192k',f'/mnt/user-data/outputs/{v}_sounds_{sys.argv[3] if len(sys.argv)>3 else "v1"}.mp4']
subprocess.run(cmd,check=True); print('ok',cmd[-1])
