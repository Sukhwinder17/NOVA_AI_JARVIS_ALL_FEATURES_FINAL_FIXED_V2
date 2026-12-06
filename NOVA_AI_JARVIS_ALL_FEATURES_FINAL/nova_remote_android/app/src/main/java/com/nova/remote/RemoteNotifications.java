package com.nova.remote;
import android.service.notification.*;
public class RemoteNotifications extends NotificationListenerService {
    static volatile RemoteNotifications current;
    @Override public void onListenerConnected(){current=this;}
    @Override public void onListenerDisconnected(){current=null;}
    @Override public void onDestroy(){current=null;super.onDestroy();}
    static String summary()throws Exception{
        RemoteNotifications r=current;if(r==null)throw new Exception("Enable NOVA notification access on the phone.");
        StringBuilder s=new StringBuilder();
        StatusBarNotification[] items=r.getActiveNotifications();
        if(items!=null)for(int i=0;i<Math.min(items.length,30);i++){
            StatusBarNotification item=items[i];if(item.getPackageName().equals(r.getPackageName()))continue;
            s.append(item.getPackageName()).append(" — ").append(new java.util.Date(item.getPostTime())).append("\n");
        }
        return s.length()==0?"No active notifications":s.toString();
    }
}
