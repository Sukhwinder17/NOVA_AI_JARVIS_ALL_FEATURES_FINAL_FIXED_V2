package com.nova.remote;
import android.accessibilityservice.*;
import android.graphics.Path;
import android.os.*;
import android.view.accessibility.*;
import org.json.JSONObject;
import java.util.concurrent.*;
public class RemoteInput extends AccessibilityService {
    static volatile RemoteInput current;
    @Override protected void onServiceConnected(){current=this;}
    @Override public void onAccessibilityEvent(AccessibilityEvent e){}
    @Override public void onInterrupt(){}
    @Override public void onDestroy(){current=null;super.onDestroy();}
    static String perform(String action,JSONObject a)throws Exception{
        RemoteInput r=current;
        if(r==null||!ScreenService.active()||!ScreenService.unlocked()||!ScreenService.matchingDisplay()||!ScreenService.controls)throw new Exception("Enable interactive controls on the phone during screen sharing.");
        CountDownLatch done=new CountDownLatch(1);boolean[] ok={false};
        new Handler(Looper.getMainLooper()).post(()->{
            try{
                if(!ScreenService.active()||!ScreenService.unlocked()||!ScreenService.matchingDisplay()||!ScreenService.controls)return;
                if("back".equals(action))ok[0]=r.performGlobalAction(GLOBAL_ACTION_BACK);
                else if("home".equals(action))ok[0]=r.performGlobalAction(GLOBAL_ACTION_HOME);
                else if("recents".equals(action))ok[0]=r.performGlobalAction(GLOBAL_ACTION_RECENTS);
                else if("type".equals(action)){
                    AccessibilityNodeInfo root=r.getRootInActiveWindow();AccessibilityNodeInfo focus=root==null?null:root.findFocus(AccessibilityNodeInfo.FOCUS_INPUT);
                    if(focus!=null&&focus.isEditable()&&!focus.isPassword()){
                        Bundle b=new Bundle();b.putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE,a.optString("text"));ok[0]=focus.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT,b);
                    }
                }else{
                    android.util.DisplayMetrics dm=ScreenService.metrics(r);
                    double x=a.optDouble("x",-1),y=a.optDouble("y",-1),x2=a.optDouble("x2",x),y2=a.optDouble("y2",y);
                    if(x<0||x>1||y<0||y>1||x2<0||x2>1||y2<0||y2>1)return;
                    Path p=new Path();p.moveTo((float)(x*dm.widthPixels),(float)(y*dm.heightPixels));if("swipe".equals(action))p.lineTo((float)(x2*dm.widthPixels),(float)(y2*dm.heightPixels));
                    ok[0]=r.dispatchGesture(new GestureDescription.Builder().addStroke(new GestureDescription.StrokeDescription(p,0,"swipe".equals(action)?400:60)).build(),null,null);
                }
            }finally{done.countDown();}
        });
        if(!done.await(3,TimeUnit.SECONDS)||!ok[0])throw new Exception("Control unavailable or rejected by Android.");
        return "Control requested.";
    }
}
