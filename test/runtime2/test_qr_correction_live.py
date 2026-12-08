#!/usr/bin/env python3
"""真机二维码纠正测试：仅拍照和计算，不下发运动。"""
import argparse,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from runtime2 import G2, G2Error
parser=argparse.ArgumentParser()
parser.add_argument('--scheme',default='SL12081819')
parser.add_argument('--output',default='/tmp/qr_correction_live_result.json')
args=parser.parse_args()
机器人=G2(timeout=45)
try:
    坐标返回=机器人.二维码纠正(模式='2图5采',方案=args.scheme)
    result={'success':True,'coordinates':坐标返回}
    Path(args.output).write_text(json.dumps(result,ensure_ascii=False,indent=2))
    print(json.dumps(result,ensure_ascii=False,indent=2))
except G2Error as error:
    result={'success':False,'error':str(error),'joint_comparison':getattr(error,'details',{}).get('joint_comparison')}
    Path(args.output).write_text(json.dumps(result,ensure_ascii=False,indent=2))
    print(json.dumps(result,ensure_ascii=False,indent=2))
    sys.exit(2)
finally:
    机器人.close()
