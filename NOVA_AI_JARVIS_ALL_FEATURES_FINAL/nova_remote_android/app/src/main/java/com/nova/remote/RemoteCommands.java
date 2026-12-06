package com.nova.remote;

import android.Manifest;
import android.app.*;
import android.content.*;
import android.content.pm.PackageManager;
import android.database.Cursor;
import android.media.*;
import android.net.*;
import android.os.*;
import android.provider.ContactsContract;
import android.telephony.SmsManager;
import org.json.*;
import java.util.concurrent.*;

final class RemoteCommands {
    static void poll(Context c, JSONObject session) throws Exception {
        if(!MainActivity.sharingEnabled(c))return;
        JSONObject q=session.optJSONObject("request");
        String pair=MainActivity.code(c);
        if(q!=null){
            String id=q.optString("id"), action=q.optString("action");
            JSONObject old=session.optJSONObject("response");
            if(id.matches("[a-f0-9]{32}") && q.optLong("expires")>System.currentTimeMillis()
                    && (old==null||!id.equals(old.optString("id")))
                    && !id.equals(MainActivity.prefs(c).getString("last_command",""))){
                // Persist before execution: uncertainty after a crash must never resend an SMS.
                if(!MainActivity.prefs(c).edit().putString("last_command",id).commit())return;
                boolean ok=true;String value;
                try{value=execute(c,action,new JSONObject(q.getString("args")));}
                catch(Exception e){ok=false;value=e.getMessage()==null?"Operation failed":e.getMessage();}
                JSONObject response=new JSONObject().put("id",id).put("ok",ok).put("value",value);
                if(MainActivity.sharingEnabled(c)&&pair.equals(MainActivity.code(c)))
                    MainActivity.db(c,pair,"/response","PUT",response.toString());
            }
        }
        runDue(c);
    }
    static void permission(Context c,String p)throws Exception{
        if(c.checkSelfPermission(p)!=PackageManager.PERMISSION_GRANTED)throw new Exception("Enable the required permission in NOVA on your phone.");
    }
    static String number(JSONObject a)throws Exception{
        String n=a.optString("number").replaceAll("[ ()-]","");
        if(!n.matches("\\+?[0-9]{5,15}"))throw new Exception("Enter a valid phone number.");
        return n;
    }
    static String message(JSONObject a)throws Exception{
        String m=a.optString("message");if(m.trim().isEmpty()||m.length()>500)throw new Exception("Message must contain 1–500 characters.");return m;
    }
    static String sms(Context c,String n,String m)throws Exception{
        permission(c,Manifest.permission.SEND_SMS);
        if(!MainActivity.sharingEnabled(c))throw new Exception("Sharing stopped.");
        SmsManager sm=SmsManager.getDefault();
        java.util.ArrayList<String> parts=sm.divideMessage(m);
        String action=c.getPackageName()+".SMS_RESULT."+MainActivity.token();
        CountDownLatch latch=new CountDownLatch(parts.size());
        java.util.concurrent.atomic.AtomicBoolean failed=new java.util.concurrent.atomic.AtomicBoolean(false);
        BroadcastReceiver receiver=new BroadcastReceiver(){@Override public void onReceive(Context ctx,Intent i){if(getResultCode()!=Activity.RESULT_OK)failed.set(true);latch.countDown();}};
        IntentFilter f=new IntentFilter(action);
        if(Build.VERSION.SDK_INT>=33)c.registerReceiver(receiver,f,Context.RECEIVER_NOT_EXPORTED);else c.registerReceiver(receiver,f);
        try{
            java.util.ArrayList<PendingIntent> sent=new java.util.ArrayList<>();
            for(int i=0;i<parts.size();i++)sent.add(PendingIntent.getBroadcast(c,i,new Intent(action).setPackage(c.getPackageName()),PendingIntent.FLAG_IMMUTABLE|PendingIntent.FLAG_ONE_SHOT));
            sm.sendMultipartTextMessage(n,null,parts,sent,null);
            if(!latch.await(25,TimeUnit.SECONDS))return "SMS submitted; carrier send result unknown. Do not retry automatically.";
            if(failed.get())throw new Exception("Android reported SMS send failure; some parts may have been sent.");
            return "Android reports SMS sent (delivery not confirmed).";
        }finally{c.unregisterReceiver(receiver);}
    }
    static String execute(Context c,String action,JSONObject a)throws Exception{
        switch(action){
            case "info":return Build.MANUFACTURER+" "+Build.MODEL+" | Android "+Build.VERSION.RELEASE+" | API "+Build.VERSION.SDK_INT;
            case "network":{
                ConnectivityManager cm=c.getSystemService(ConnectivityManager.class);
                NetworkCapabilities n=cm.getNetworkCapabilities(cm.getActiveNetwork());
                return n==null?"Offline":n.hasTransport(NetworkCapabilities.TRANSPORT_WIFI)?"Wi-Fi":n.hasTransport(NetworkCapabilities.TRANSPORT_CELLULAR)?"Mobile data":"Other network";
            }
            case "ring":{
                Ringtone r=RingtoneManager.getRingtone(c,RingtoneManager.getDefaultUri(RingtoneManager.TYPE_RINGTONE));
                if(r==null)throw new Exception("No ringtone available.");
                new Handler(Looper.getMainLooper()).post(()->{if(!MainActivity.sharingEnabled(c))return;r.play();new Handler(Looper.getMainLooper()).postDelayed(r::stop,15000);});
                return "Ring requested for 15 seconds; phone volume and silent settings apply.";
            }
            case "contacts":{
                permission(c,Manifest.permission.READ_CONTACTS);
                String query=a.optString("query").trim();if(query.isEmpty()||query.length()>100)throw new Exception("Enter a contact name.");
                StringBuilder out=new StringBuilder();
                try(Cursor cur=c.getContentResolver().query(ContactsContract.CommonDataKinds.Phone.CONTENT_URI,new String[]{ContactsContract.CommonDataKinds.Phone.DISPLAY_NAME,ContactsContract.CommonDataKinds.Phone.NUMBER},ContactsContract.CommonDataKinds.Phone.DISPLAY_NAME+" LIKE ?",new String[]{"%"+query+"%"},null)){
                    if(cur!=null)for(int i=0;i<20&&cur.moveToNext();i++)out.append(cur.getString(0)).append(": ").append(cur.getString(1)).append("\n");
                }
                return out.length()==0?"No matching contacts":out.toString();
            }
            case "notifications":return RemoteNotifications.summary();
            case "sms":return sms(c,number(a),message(a));
            case "schedule":{
                permission(c,Manifest.permission.SEND_SMS);
                long when=a.optLong("when");long now=System.currentTimeMillis();
                if(when<=now+5000||when>now+7*86400000L)throw new Exception("Choose a future time within seven days.");
                JSONObject jobs=jobs(c);if(jobs.length()>=20)throw new Exception("Schedule limit reached.");
                String id=MainActivity.token();jobs.put(id,new JSONObject().put("number",number(a)).put("message",message(a)).put("when",when));save(c,jobs);
                return "Saved on phone: "+id+"; sends only if approved sharing is running at the scheduled time.";
            }
            case "schedules":return jobs(c).toString(2);
            case "cancel":{JSONObject jobs=jobs(c);String id=a.optString("id");if(!jobs.has(id))throw new Exception("Schedule not found.");jobs.remove(id);save(c,jobs);return "Schedule cancelled.";}
            case "request_screen":return MainActivity.requestScreen(c);
            case "frame":if(ScreenService.localActive())throw new Exception("Local-only screen session.");return ScreenService.frame();
            case "tap":case "swipe":case "back":case "home":case "recents":case "type":if(ScreenService.localActive())throw new Exception("Local-only screen session.");return RemoteInput.perform(action,a);
            default:throw new Exception("Unsupported action.");
        }
    }
    static JSONObject jobs(Context c)throws Exception{return new JSONObject(MainActivity.prefs(c).getString("scheduled_sms","{}"));}
    static void save(Context c,JSONObject j)throws Exception{if(!MainActivity.sharingEnabled(c))throw new Exception("Sharing stopped; schedules cancelled.");if(!MainActivity.prefs(c).edit().putString("scheduled_sms",j.toString()).commit())throw new Exception("Unable to save schedule.");}
    static void runDue(Context c)throws Exception{
        JSONObject j=jobs(c);java.util.ArrayList<String> ids=new java.util.ArrayList<>();j.keys().forEachRemaining(ids::add);
        for(String id:ids){
            JSONObject a=j.getJSONObject(id);long now=System.currentTimeMillis(),when=a.getLong("when");
            if(now<when)continue;
            j.remove(id);save(c,j);
            // Never send a stale message after a long outage or explicit stop.
            if(now-when>60000||!MainActivity.sharingEnabled(c))continue;
            try{String result=sms(c,number(a),message(a));status(c,result);}catch(Exception e){status(c,"Scheduled SMS failed or result unknown.");}
        }
    }
    static void status(Context c,String text){
        NotificationManager nm=c.getSystemService(NotificationManager.class);
        nm.notify(19,new Notification.Builder(c,MainActivity.CHANNEL).setSmallIcon(android.R.drawable.ic_dialog_info).setContentTitle("NOVA scheduled SMS").setContentText(text).setAutoCancel(true).build());
    }
}
