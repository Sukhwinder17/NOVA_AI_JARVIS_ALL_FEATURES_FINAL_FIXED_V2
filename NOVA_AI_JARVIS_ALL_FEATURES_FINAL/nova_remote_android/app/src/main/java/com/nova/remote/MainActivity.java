package com.nova.remote;

import android.Manifest;
import android.app.*;
import android.content.*;
import android.content.pm.PackageManager;
import android.os.*;
import android.widget.*;
import android.view.View;
import org.json.JSONObject;
import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.security.SecureRandom;
import java.util.concurrent.*;

public class MainActivity extends Activity {
    static final String HOST="https://nova-phone-connect.web.app/__/firebase/init.json";
    static final String DB="https://nova-phone-connect-default-rtdb.asia-southeast1.firebasedatabase.app";
    static final ExecutorService WORK=Executors.newSingleThreadExecutor();
    static final String CHANNEL="nova_link";
    static android.content.SharedPreferences prefs(Context c){return c.getSharedPreferences("link",MODE_PRIVATE);}
    static String apiKey="",idToken="",uid="";
    static long until=0;
    static String encode(String s)throws Exception{return URLEncoder.encode(s,"UTF-8");}
    static String http(String url,String method,String body,String type)throws Exception{
        HttpURLConnection c=(HttpURLConnection)new URL(url).openConnection();
        c.setConnectTimeout(12000);c.setReadTimeout(12000);c.setInstanceFollowRedirects(false);c.setRequestMethod(method);
        try{
            if(body!=null){c.setDoOutput(true);c.setRequestProperty("Content-Type",type);try(OutputStream out=c.getOutputStream()){out.write(body.getBytes(StandardCharsets.UTF_8));}}
            int code=c.getResponseCode();if(code<200||code>=300)throw new IOException("Server rejected request ("+code+"). Check authentication, network and rules.");
            try(InputStream in=c.getInputStream();ByteArrayOutputStream out=new ByteArrayOutputStream()){byte[] b=new byte[4096];int n;while((n=in.read(b))!=-1){if(out.size()+n>262144)throw new IOException("Response too large");out.write(b,0,n);}return out.toString("UTF-8");}
        }finally{c.disconnect();}
    }
    static synchronized void auth(Context c)throws Exception{
        if(System.currentTimeMillis()<until&&!idToken.isEmpty())return;
        if(apiKey.isEmpty()){JSONObject j=new JSONObject(http(HOST,"GET",null,null));if(!"nova-phone-connect".equals(j.getString("projectId")))throw new IOException("Wrong project");apiKey=j.getString("apiKey");}
        String refresh=prefs(c).getString("refresh","");
        JSONObject j;
        if(refresh.isEmpty()){
            j=new JSONObject(http("https://identitytoolkit.googleapis.com/v1/accounts:signUp?key="+encode(apiKey),"POST","{\"returnSecureToken\":true}","application/json"));
            uid=j.getString("localId");idToken=j.getString("idToken");refresh=j.getString("refreshToken");
        }else{
            j=new JSONObject(http("https://securetoken.googleapis.com/v1/token?key="+encode(apiKey),"POST","grant_type=refresh_token&refresh_token="+encode(refresh),"application/x-www-form-urlencoded"));
            uid=j.getString("user_id");idToken=j.getString("id_token");refresh=j.getString("refresh_token");
        }
        prefs(c).edit().putString("refresh",refresh).commit();until=System.currentTimeMillis()+50*60*1000;
    }
    static synchronized String db(Context c,String code,String suffix,String method,String body)throws Exception{
        if(!code.matches("[a-f0-9]{32}"))throw new IOException("No saved invitation");
        auth(c);return http(DB+"/novaPairV1/"+code+suffix+".json?auth="+encode(idToken),method,body,"application/json");
    }
    static String code(Context c){return prefs(c).getString("code","");}
    static JSONObject session(Context c)throws Exception{
        String raw=db(c,code(c),"","GET",null);if("null".equals(raw))throw new IOException("Pairing removed");
        JSONObject j=new JSONObject(raw);if(!uid.equals(j.optString("owner")))throw new IOException("Not your pairing");return j;
    }
    static String token(){byte[] b=new byte[16];new SecureRandom().nextBytes(b);StringBuilder s=new StringBuilder();for(byte x:b)s.append(String.format("%02x",x&255));return s.toString();}
    TextView text; Button approve; String pendingPeer=""; boolean busy=false; Handler ui=new Handler(Looper.getMainLooper());
    interface Job{String run()throws Exception;}
    void job(Job j){if(busy)return;busy=true;text.setText("Working...");WORK.execute(()->{String out;try{out=j.run();}catch(Exception e){out=e.getMessage();}final String result=out;runOnUiThread(()->{busy=false;text.setText(result);approve.setEnabled(!pendingPeer.isEmpty());});});}
    Button button(LinearLayout root,String label,View.OnClickListener fn){Button b=new Button(this);b.setText(label);b.setOnClickListener(fn);root.addView(b);return b;}
    @Override public void onCreate(Bundle saved){super.onCreate(saved);LinearLayout root=new LinearLayout(this);root.setOrientation(LinearLayout.VERTICAL);root.setPadding(24,24,24,24);ScrollView scroll=new ScrollView(this);scroll.addView(root);setContentView(scroll);
        TextView title=new TextView(this);title.setText("NOVA Remote Companion");title.setTextSize(24);root.addView(title);
        TextView details=new TextView(this);details.setText("Pair your own laptop. With your approval, share model and battery status while the visible service runs. Stop sharing or revoke anytime.");root.addView(details);
        text=new TextView(this);text.setTextIsSelectable(true);text.setText(code(this).isEmpty()?"Create a new invitation.":"Saved pairing found. Check pairing to reconnect.");root.addView(text);
        button(root,"Create invitation",v->job(()->{if(!code(this).isEmpty())throw new IOException("Revoke previous invitation first.");auth(this);String key=token();JSONObject data=new JSONObject().put("owner",uid).put("expires",System.currentTimeMillis()+300000);db(this,key,"","PUT",data.toString());prefs(this).edit().putString("code",key).commit();return "Copy invitation privately to your laptop:\n"+key+"\nExpires in 5 minutes. Tap Check pairing after requesting."; }));
        button(root,"Copy invitation",v->{String key=code(this);if(!key.isEmpty()){((android.content.ClipboardManager)getSystemService(CLIPBOARD_SERVICE)).setPrimaryClip(ClipData.newPlainText("NOVA invitation",key));Toast.makeText(this,"Copied. Share privately.",Toast.LENGTH_SHORT).show();}});
        button(root,"Check pairing",v->job(()->{pendingPeer="";JSONObject j=session(this);if(j.optBoolean("approved"))return "Approved pairing. Tap Start sharing to connect.";if(j.optLong("expires")<System.currentTimeMillis())return "Expired. Revoke and create a new invitation.";pendingPeer=j.optString("peer");return pendingPeer.isEmpty()?"Waiting for laptop request.":"Compare this laptop identity before approval:\n"+pendingPeer;}));
        approve=button(root,"Approve matching laptop",v->{final String peer=pendingPeer;if(peer.isEmpty())return;new AlertDialog.Builder(this).setTitle("Authorize your laptop?").setMessage("Approve only if this matches your laptop identity:\n"+peer+"\nShare battery and model while the service is running.").setNegativeButton("Cancel",null).setPositiveButton("Approve",(d,w)->job(()->{JSONObject j=session(this);if(!peer.equals(j.optString("peer")))throw new IOException("Request changed");db(this,code(this),"/approved","PUT","true");pendingPeer="";return "Approved. Tap Start sharing."; })).show();});approve.setEnabled(false);
        button(root,"Start sharing / reconnect",v->{if(Build.VERSION.SDK_INT>=33&&checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS)!=PackageManager.PERMISSION_GRANTED){requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS},2);return;}if(code(this).isEmpty()){text.setText("Pair first.");return;}startForegroundService(new Intent(this,LinkService.class));text.setText("Connection service started. Check the notification and desktop status.");});
        button(root,"Stop sharing",v->{stopService(new Intent(this,LinkService.class));text.setText("Service stopped. Desktop marks it offline after the heartbeat expires.");});
        button(root,"Revoke pairing",v->{new AlertDialog.Builder(this).setMessage("Revoke access from the paired laptop?").setNegativeButton("Cancel",null).setPositiveButton("Revoke",(d,w)->{stopService(new Intent(this,LinkService.class));job(()->{String key=code(this);if(!key.isEmpty())db(this,key,"","DELETE",null);prefs(this).edit().remove("code").commit();pendingPeer="";return "Pairing revoked.";});}).show();});
    }
    public static class LinkService extends Service {
        ScheduledExecutorService timer;volatile boolean stopped=false;
        Notification notification(String message){PendingIntent open=PendingIntent.getActivity(this,0,new Intent(this,MainActivity.class),PendingIntent.FLAG_IMMUTABLE);PendingIntent stop=PendingIntent.getService(this,1,new Intent(this,LinkService.class).setAction("STOP"),PendingIntent.FLAG_IMMUTABLE);return new Notification.Builder(this,CHANNEL).setSmallIcon(android.R.drawable.stat_notify_sync).setContentTitle("NOVA device sharing").setContentText(message).setContentIntent(open).addAction(android.R.drawable.ic_menu_close_clear_cancel,"Stop",stop).setOngoing(true).build();}
        @Override public int onStartCommand(Intent i,int flags,int startId){if(i!=null&&"STOP".equals(i.getAction())){stopSelf();return START_NOT_STICKY;}if(timer!=null)return START_NOT_STICKY;
            if(Build.VERSION.SDK_INT>=33&&checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS)!=PackageManager.PERMISSION_GRANTED){stopSelf();return START_NOT_STICKY;}
            NotificationManager nm=getSystemService(NotificationManager.class);nm.createNotificationChannel(new NotificationChannel(CHANNEL,"NOVA connection",NotificationManager.IMPORTANCE_LOW));startForeground(17,notification("Connecting to approved laptop"));
            timer=Executors.newSingleThreadScheduledExecutor();timer.scheduleWithFixedDelay(()->{try{if(stopped)return;JSONObject s=session(this);if(!s.optBoolean("approved")){nm.notify(17,notification("Not approved — open app"));stopSelf();return;}if(stopped)return;BatteryManager bm=getSystemService(BatteryManager.class);int battery=bm.getIntProperty(BatteryManager.BATTERY_PROPERTY_CAPACITY);if(battery<0||battery>100)battery=-1;JSONObject d=new JSONObject().put("model",Build.MODEL.substring(0,Math.min(Build.MODEL.length(),120))).put("battery",battery).put("seen",new JSONObject().put(".sv","timestamp"));db(this,code(this),"/status","PUT",d.toString());if(!stopped)nm.notify(17,notification("Sharing battery and model with paired laptop"));}catch(Exception e){if(!stopped)nm.notify(17,notification("Offline / retrying — open app to check pairing"));}},0,30,TimeUnit.SECONDS);
            return START_NOT_STICKY;}
        @Override public void onTimeout(int startId,int fgsType){stopSelf();}
        @Override public void onDestroy(){stopped=true;if(timer!=null)timer.shutdownNow();stopForeground(STOP_FOREGROUND_REMOVE);super.onDestroy();}
        @Override public IBinder onBind(Intent i){return null;}
    }
}
