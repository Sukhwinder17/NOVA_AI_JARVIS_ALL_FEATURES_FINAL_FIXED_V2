package com.nova.remote;
import android.app.*;
import android.content.*;
import android.os.*;

public class LocalLinkService extends Service {
    static volatile LocalLinkService current;
    static final String CHANNEL="nova_local_link";
    static final String CAPTURE_ACTION="com.nova.remote.LOCAL_CAPTURE_REQUEST";
    static final int NOTICE=61, REQUEST=62;
    volatile String localStatus="Starting";
    LocalMirror server;
    long lastRequest=0;
    Notification notice(boolean connected){
        Intent open=new Intent(this,MainActivity.class);
        PendingIntent show=PendingIntent.getActivity(this,61,open,PendingIntent.FLAG_IMMUTABLE);
        PendingIntent stop=PendingIntent.getService(this,61,new Intent(this,LocalLinkService.class).setAction("STOP"),PendingIntent.FLAG_IMMUTABLE);
        return new Notification.Builder(this,CHANNEL).setSmallIcon(android.R.drawable.stat_notify_sync)
            .setContentTitle("NOVA local connection").setContentText(connected?"Laptop connected":"Waiting for saved laptop")
            .setContentIntent(show).addAction(android.R.drawable.ic_menu_close_clear_cancel,"Stop",stop).setOnlyAlertOnce(true).setOngoing(true).build();
    }
    void updateNotice(boolean connected){if(current==this)getSystemService(NotificationManager.class).notify(NOTICE,notice(connected));}
    synchronized void requestCapture(){
        if(current!=this||!MainActivity.notificationsAllowed(this))return;
        long now=SystemClock.elapsedRealtime();if(lastRequest!=0&&now-lastRequest<15000)return;lastRequest=now;
        NotificationManager nm=getSystemService(NotificationManager.class);
        nm.createNotificationChannel(new NotificationChannel("nova_local_capture_request","NOVA screen approval",NotificationManager.IMPORTANCE_HIGH));
        Intent intent=new Intent(this,MainActivity.class).setAction(CAPTURE_ACTION).addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP|Intent.FLAG_ACTIVITY_SINGLE_TOP);
        PendingIntent click=PendingIntent.getActivity(this,62,intent,PendingIntent.FLAG_IMMUTABLE|PendingIntent.FLAG_UPDATE_CURRENT);
        nm.notify(REQUEST,new Notification.Builder(this,"nova_local_capture_request").setSmallIcon(android.R.drawable.ic_dialog_info)
            .setContentTitle("NOVA requests screen sharing").setContentText("Tap to review Android screen-sharing approval.")
            .setContentIntent(click).setAutoCancel(true).setTimeoutAfter(120000).build());
    }
    @Override public int onStartCommand(Intent intent,int flags,int id){
        if(intent!=null&&"STOP".equals(intent.getAction())){MainActivity.prefs(this).edit().putBoolean("local_link_enabled",false).commit();stopSelf();return START_NOT_STICKY;}
        if(!MainActivity.prefs(this).getBoolean("local_link_enabled",false)||!MainActivity.notificationsAllowed(this)){stopSelf();return START_NOT_STICKY;}
        String addr=MainActivity.prefs(this).getString(LocalMirror.ADDRESS,""),secret=MainActivity.prefs(this).getString(LocalMirror.SECRET,"");
        if(addr.isEmpty()||!secret.matches("[a-f0-9]{32}")){stopSelf();return START_NOT_STICKY;}
        NotificationManager nm=getSystemService(NotificationManager.class);
        nm.createNotificationChannel(new NotificationChannel(CHANNEL,"NOVA local connection",NotificationManager.IMPORTANCE_LOW));
        if(nm.getNotificationChannel(CHANNEL).getImportance()==NotificationManager.IMPORTANCE_NONE){stopSelf();return START_NOT_STICKY;}
        startForeground(NOTICE,notice(false));current=this;
        if(server!=null&&!server.closed&&addr.equals(server.address)&&secret.equals(server.secret))return START_STICKY;
        if(server!=null)server.close();
        localStatus="Starting local server at "+addr+":"+LocalMirror.PORT;
        server=new LocalMirror(this,addr,secret);server.start();return START_STICKY;
    }
    @Override public void onDestroy(){
        current=null;if(server!=null)server.close();
        if(ScreenService.localActive())stopService(new Intent(this,ScreenService.class));
        getSystemService(NotificationManager.class).cancel(REQUEST);stopForeground(STOP_FOREGROUND_REMOVE);super.onDestroy();
    }
    @Override public IBinder onBind(Intent i){return null;}
}
