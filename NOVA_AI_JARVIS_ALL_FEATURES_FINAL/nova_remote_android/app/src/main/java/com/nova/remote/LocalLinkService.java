package com.nova.remote;
import android.app.*;
import android.content.*;
import android.os.*;

public class LocalLinkService extends Service {
    static volatile LocalLinkService current;
    static final String CHANNEL="nova_local_link";
    static final String CAPTURE_ACTION="com.nova.remote.LOCAL_CAPTURE_REQUEST";
    static final int NOTICE=61, REQUEST=62, UNLOCK_NOTICE=63;
    volatile String localStatus="Starting";
    volatile LocalMirror server;
    final Handler monitor=new Handler(Looper.getMainLooper());
    long lastRequest=0, missingSince=0, lastUnlockRequest=0;
    boolean foreground=false;
    static boolean notificationsVisible(Context c){
        NotificationManager nm=c.getSystemService(NotificationManager.class);
        NotificationChannel channel=nm.getNotificationChannel(CHANNEL);
        return MainActivity.notificationsAllowed(c)&&(channel==null||channel.getImportance()!=NotificationManager.IMPORTANCE_NONE);
    }
    final Runnable checkLink=new Runnable(){
        @Override public void run(){
            if(current!=LocalLinkService.this)return;
            if(!MainActivity.prefs(LocalLinkService.this).getBoolean("local_link_enabled",false)||!notificationsVisible(LocalLinkService.this)){
                stopSelf();return;
            }
            String addr=MainActivity.prefs(LocalLinkService.this).getString(LocalMirror.ADDRESS,"");
            String secret=MainActivity.prefs(LocalLinkService.this).getString(LocalMirror.SECRET,"");
            if(!secret.matches("[a-f0-9]{32}")){stopSelf();return;}
            boolean present;
            try{present=java.util.Arrays.asList(LocalMirror.addresses()).contains(addr);}
            catch(Exception e){localStatus="Checking local network";monitor.postDelayed(this,5000);return;}
            if(!present){
                if(missingSince==0)missingSince=SystemClock.elapsedRealtime();
                if(server!=null){server.close();server=null;}
                localStatus="Saved hotspot interface unavailable";
                if(SystemClock.elapsedRealtime()-missingSince>=15000){stopSelf();return;}
            }else{
                missingSince=0;
                if(server==null||server.closed||!addr.equals(server.address)||!secret.equals(server.secret)){
                    if(server!=null)server.close();
                    localStatus="Waiting for saved laptop";
                    server=new LocalMirror(LocalLinkService.this,addr,secret);server.start();
                }
            }
            monitor.postDelayed(this,5000);
        }
    };
    Notification notice(boolean connected){
        Intent open=new Intent(this,MainActivity.class);
        PendingIntent show=PendingIntent.getActivity(this,61,open,PendingIntent.FLAG_IMMUTABLE);
        PendingIntent stop=PendingIntent.getService(this,61,new Intent(this,LocalLinkService.class).setAction("STOP"),PendingIntent.FLAG_IMMUTABLE);
        return new Notification.Builder(this,CHANNEL).setSmallIcon(android.R.drawable.stat_notify_sync)
            .setContentTitle("NOVA • Phone connection").setContentText(connected?"Laptop connected • Tap Stop to disconnect":"Ready for your paired laptop • Tap Stop to disconnect")
            .setContentIntent(show).addAction(android.R.drawable.ic_menu_close_clear_cancel,"Stop",stop).setCategory(Notification.CATEGORY_SERVICE).setOnlyAlertOnce(true).setOngoing(true).build();
    }
    void updateNotice(boolean connected){if(current==this&&foreground&&notificationsVisible(this))getSystemService(NotificationManager.class).notify(NOTICE,notice(connected));}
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
    static final String UNLOCK_CHANNEL="nova_unlock_requests";
    static void prepareUnlockChannel(Context c){
        NotificationManager nm=c.getSystemService(NotificationManager.class);
        NotificationChannel channel=new NotificationChannel(UNLOCK_CHANNEL,"NOVA unlock requests",NotificationManager.IMPORTANCE_HIGH);
        channel.setDescription("Visible requests to authenticate locally on this phone");
        channel.setLockscreenVisibility(Notification.VISIBILITY_PUBLIC);
        nm.createNotificationChannel(channel);
    }
    synchronized String requestUnlock(){
        if(current!=this||!notificationsVisible(this)||!MainActivity.prefs(this).getBoolean("local_link_enabled",false))return "Connection unavailable";
        if("unlocked".equals(ScreenService.deviceState(this)))return "Phone is already unlocked";
        long now=SystemClock.elapsedRealtime();
        if(lastUnlockRequest!=0&&now-lastUnlockRequest<15000)return "Unlock request already sent; check phone notifications";
        NotificationManager nm=getSystemService(NotificationManager.class);
        String channel=UNLOCK_CHANNEL;
        prepareUnlockChannel(this);
        if(nm.getNotificationChannel(channel).getImportance()==NotificationManager.IMPORTANCE_NONE)return "Enable NOVA unlock notifications in phone settings";
        lastUnlockRequest=now;
        Intent open=new Intent(this,UnlockActivity.class).putExtra("expires",now+120000);
        PendingIntent click=PendingIntent.getActivity(this,UNLOCK_NOTICE,open,PendingIntent.FLAG_IMMUTABLE|PendingIntent.FLAG_UPDATE_CURRENT);
        nm.notify(UNLOCK_NOTICE,new Notification.Builder(this,channel).setSmallIcon(android.R.drawable.ic_lock_idle_lock)
            .setContentTitle("NOVA requests unlock").setContentText("Tap to open Android authentication. Enter your pattern on the phone.")
            .setVisibility(Notification.VISIBILITY_PUBLIC).setContentIntent(click).setAutoCancel(true).setTimeoutAfter(120000).build());
        return "Unlock request sent; tap notification on phone";
    }
    @Override public int onStartCommand(Intent intent,int flags,int id){
        if(intent!=null&&"STOP".equals(intent.getAction())){MainActivity.prefs(this).edit().putBoolean("local_link_enabled",false).commit();stopSelf();return START_NOT_STICKY;}
        if(!MainActivity.prefs(this).getBoolean("local_link_enabled",false)||!MainActivity.notificationsAllowed(this)){stopSelf();return START_NOT_STICKY;}
        String addr=MainActivity.prefs(this).getString(LocalMirror.ADDRESS,""),secret=MainActivity.prefs(this).getString(LocalMirror.SECRET,"");
        if(addr.isEmpty()||!secret.matches("[a-f0-9]{32}")){stopSelf();return START_NOT_STICKY;}
        NotificationManager nm=getSystemService(NotificationManager.class);
        nm.createNotificationChannel(new NotificationChannel(CHANNEL,"NOVA local connection",NotificationManager.IMPORTANCE_LOW));
        if(nm.getNotificationChannel(CHANNEL).getImportance()==NotificationManager.IMPORTANCE_NONE){stopSelf();return START_NOT_STICKY;}
        if(!foreground){startForeground(NOTICE,notice(false));foreground=true;}
        current=this;
        monitor.removeCallbacks(checkLink);
        monitor.post(checkLink);
        return START_STICKY;
    }
    @Override public void onTaskRemoved(Intent rootIntent){super.onTaskRemoved(rootIntent); /* Closing the activity does not stop the foreground service. */}
    @Override public void onDestroy(){
        monitor.removeCallbacks(checkLink);foreground=false;
        current=null;if(server!=null)server.close();
        if(ScreenService.localActive())stopService(new Intent(this,ScreenService.class));
        getSystemService(NotificationManager.class).cancel(REQUEST);getSystemService(NotificationManager.class).cancel(UNLOCK_NOTICE);stopForeground(STOP_FOREGROUND_REMOVE);super.onDestroy();
    }
    @Override public IBinder onBind(Intent i){return null;}
}
