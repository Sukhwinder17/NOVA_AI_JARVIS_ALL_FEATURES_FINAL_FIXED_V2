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
    static boolean sharingEnabled(Context c){return prefs(c).getBoolean("sharing_enabled",false);}
    static boolean notificationsAllowed(Context c){
        NotificationManager nm=c.getSystemService(NotificationManager.class);
        return (Build.VERSION.SDK_INT<33||c.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS)==PackageManager.PERMISSION_GRANTED)
                &&nm.areNotificationsEnabled()
                &&(nm.getNotificationChannel(CHANNEL)==null||nm.getNotificationChannel(CHANNEL).getImportance()!=NotificationManager.IMPORTANCE_NONE);
    }
    static void setSharing(Context c,boolean enabled){prefs(c).edit().putBoolean("sharing_enabled",enabled).commit();}
    static void resumeNotice(Context c){
        if(!sharingEnabled(c)||!notificationsAllowed(c))return;
        NotificationManager nm=c.getSystemService(NotificationManager.class);
        nm.createNotificationChannel(new NotificationChannel(CHANNEL,"NOVA connection",NotificationManager.IMPORTANCE_LOW));
        PendingIntent open=PendingIntent.getActivity(c,20,new Intent(c,MainActivity.class),PendingIntent.FLAG_UPDATE_CURRENT|PendingIntent.FLAG_IMMUTABLE);
        nm.notify(18,new Notification.Builder(c,CHANNEL).setSmallIcon(android.R.drawable.ic_dialog_info)
                .setContentTitle("NOVA sharing paused").setContentText("Open NOVA to resume your approved connection.")
                .setContentIntent(open).setAutoCancel(true).build());
    }
    static final String SCREEN_REQUEST_ACTION="com.nova.remote.APPROVE_SCREEN_REQUEST";
    static final String SCREEN_REQUEST_CHANNEL="nova_screen_requests";
    static final int SCREEN_REQUEST_NOTIFICATION=34;
    static synchronized void clearScreenRequest(Context c){
        prefs(c).edit().remove("screen_request_nonce").remove("screen_request_pair").remove("screen_request_expiry").commit();
        c.getSystemService(NotificationManager.class).cancel(SCREEN_REQUEST_NOTIFICATION);
    }
    static synchronized String requestScreen(Context c)throws Exception{
        if(!sharingEnabled(c)||!notificationsAllowed(c))throw new IOException("Phone sharing or notifications are disabled.");
        if(ScreenService.active())return "SCREEN_ACTIVE";
        NotificationManager nm=c.getSystemService(NotificationManager.class);
        nm.createNotificationChannel(new NotificationChannel(SCREEN_REQUEST_CHANNEL,"NOVA screen approval requests",NotificationManager.IMPORTANCE_HIGH));
        if(nm.getNotificationChannel(SCREEN_REQUEST_CHANNEL).getImportance()==NotificationManager.IMPORTANCE_NONE)
            throw new IOException("Enable NOVA screen approval notifications on the phone.");
        long now=System.currentTimeMillis();
        if(prefs(c).getLong("screen_request_expiry",0)>now&&code(c).equals(prefs(c).getString("screen_request_pair","")))return "APPROVAL_PENDING";
        String nonce=token();
        if(!prefs(c).edit().putString("screen_request_nonce",nonce).putString("screen_request_pair",code(c)).putLong("screen_request_expiry",now+120000).commit())
            throw new IOException("Unable to save screen approval request.");
        Intent open=new Intent(c,MainActivity.class).setAction(SCREEN_REQUEST_ACTION).putExtra("nonce",nonce).addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP|Intent.FLAG_ACTIVITY_SINGLE_TOP);
        PendingIntent click=PendingIntent.getActivity(c,34,open,PendingIntent.FLAG_UPDATE_CURRENT|PendingIntent.FLAG_IMMUTABLE);
        nm.notify(SCREEN_REQUEST_NOTIFICATION,new Notification.Builder(c,SCREEN_REQUEST_CHANNEL)
            .setSmallIcon(android.R.drawable.ic_dialog_info).setContentTitle("NOVA: laptop requests screen sharing")
            .setContentText("Tap to review and approve screen mirroring. Request expires in 2 minutes.")
            .setContentIntent(click).setAutoCancel(true).setTimeoutAfter(120000).setVisibility(Notification.VISIBILITY_PRIVATE).build());
        return "APPROVAL_PENDING";
    }
    static synchronized boolean consumeScreenRequest(Context c,String nonce){
        boolean valid=nonce!=null&&nonce.equals(prefs(c).getString("screen_request_nonce",""))&&sharingEnabled(c)
            &&code(c).equals(prefs(c).getString("screen_request_pair",""))&&prefs(c).getLong("screen_request_expiry",0)>System.currentTimeMillis();
        if(valid)clearScreenRequest(c);
        return valid;
    }
    void handleScreenRequest(Intent intent){
        if(intent==null||!SCREEN_REQUEST_ACTION.equals(intent.getAction()))return;
        String nonce=intent.getStringExtra("nonce");
        intent.setAction(null);intent.removeExtra("nonce");
        if(!consumeScreenRequest(this,nonce)){text.setText("Screen request expired or sharing stopped. Request again from NOVA.");return;}
        if(busy){text.setText("Finish the current operation and request screen sharing again.");return;}
        final String pair=code(this);
        job(()->{
            if(!sharingEnabled(this)||!pair.equals(code(this))||!session(this).optBoolean("approved"))return "Screen request no longer authorized.";
            runOnUiThread(()->{
                if(!isFinishing()&&!isDestroyed()&&sharingEnabled(this)&&pair.equals(code(this)))startCapture();
            });
            return "Review the screen sharing request. Android will ask for capture approval.";
        });
    }
    @Override protected void onNewIntent(Intent intent){super.onNewIntent(intent);setIntent(intent);handleScreenRequest(intent);}
    static void stopSharing(Context c){
        setSharing(c,false);clearScreenRequest(c);c.getSharedPreferences("link",MODE_PRIVATE).edit().remove("scheduled_sms").commit();c.stopService(new Intent(c,ScreenService.class));c.stopService(new Intent(c,LinkService.class));
        c.getSystemService(NotificationManager.class).cancel(18);
    }
    public static class BootReceiver extends BroadcastReceiver {
        @Override public void onReceive(Context c,Intent i){
            if(!Intent.ACTION_BOOT_COMPLETED.equals(i.getAction())||!sharingEnabled(c)||code(c).isEmpty()||!notificationsAllowed(c))return;
            if(Build.VERSION.SDK_INT>=35){resumeNotice(c);return;}
            try{c.startForegroundService(new Intent(c,LinkService.class));}
            catch(RuntimeException e){resumeNotice(c);}
        }
    }
    static JSONObject session(Context c)throws Exception{
        String raw=db(c,code(c),"","GET",null);if("null".equals(raw))throw new IOException("Pairing removed");
        JSONObject j=new JSONObject(raw);if(!uid.equals(j.optString("owner")))throw new IOException("Not your pairing");return j;
    }
    static String token(){byte[] b=new byte[16];new SecureRandom().nextBytes(b);StringBuilder s=new StringBuilder();for(byte x:b)s.append(String.format("%02x",x&255));return s.toString();}
    TextView text; Button approve; String pendingPeer=""; boolean busy=false; Handler ui=new Handler(Looper.getMainLooper());
    interface Job{String run()throws Exception;}
    void job(Job j){if(busy)return;busy=true;text.setText("Working...");WORK.execute(()->{String out;try{out=j.run();}catch(Exception e){out=e.getMessage();}final String result=out;runOnUiThread(()->{busy=false;text.setText(result);approve.setEnabled(!pendingPeer.isEmpty());updatePermissions();});});}
    Button button(LinearLayout root,String label,View.OnClickListener fn){Button b=new Button(this);b.setText(label);b.setOnClickListener(fn);root.addView(b);return b;}
    TextView permissionsView;
    boolean setupCaptureControls=false;
    boolean capturePending=false;
    boolean localCapturePending=false;
    String localTicket="";
    boolean pairingSetup=false;
    int setupStep=0;
    static final int SETUP_RUNTIME=41,SETUP_NOTIFICATIONS=42,SETUP_ACCESSIBILITY=43;
    String permissionSummary(){
        boolean contacts=checkSelfPermission(Manifest.permission.READ_CONTACTS)==PackageManager.PERMISSION_GRANTED;
        boolean sms=checkSelfPermission(Manifest.permission.SEND_SMS)==PackageManager.PERMISSION_GRANTED;
        boolean listener=Build.VERSION.SDK_INT>=27?getSystemService(NotificationManager.class).isNotificationListenerAccessGranted(new ComponentName(this,RemoteNotifications.class)):RemoteNotifications.current!=null;
        boolean input=RemoteInput.current!=null;
        return "Connection: "+(sharingEnabled(this)?"Enabled":"Not started")
            +"\nSharing notifications: "+(notificationsAllowed(this)?"Allowed":"Required")
            +"\nContacts: "+(contacts?"Allowed":"Not granted")
            +"\nSMS: "+(sms?"Allowed":"Not granted")
            +"\nNotification summaries: "+(listener?"Allowed":"Not granted")
            +"\nAccessibility: "+(input?"Enabled":"Not enabled")
            +"\nScreen session: "+(ScreenService.active()?"Active":"Not active")
            +"\nInteractive screen session: "+(ScreenService.active()&&ScreenService.controls?"Enabled":"Off");
    }
    void updatePermissions(){if(permissionsView!=null)permissionsView.setText(permissionSummary());}
    @Override protected void onResume(){super.onResume();updatePermissions();}
    void requestMissingPermissions(){
        java.util.ArrayList<String> missing=new java.util.ArrayList<>();
        if(Build.VERSION.SDK_INT>=33&&checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS)!=PackageManager.PERMISSION_GRANTED)missing.add(Manifest.permission.POST_NOTIFICATIONS);
        if(checkSelfPermission(Manifest.permission.READ_CONTACTS)!=PackageManager.PERMISSION_GRANTED)missing.add(Manifest.permission.READ_CONTACTS);
        if(checkSelfPermission(Manifest.permission.SEND_SMS)!=PackageManager.PERMISSION_GRANTED)missing.add(Manifest.permission.SEND_SMS);
        if(missing.isEmpty()){text.setText("All requested runtime permissions are already granted.");updatePermissions();return;}
        requestPermissions(missing.toArray(new String[0]),3);
    }
    boolean notificationAccess(){
        return Build.VERSION.SDK_INT>=27?getSystemService(NotificationManager.class).isNotificationListenerAccessGranted(new ComponentName(this,RemoteNotifications.class)):RemoteNotifications.current!=null;
    }
    boolean accessibilityEnabled(){
        android.view.accessibility.AccessibilityManager manager=getSystemService(android.view.accessibility.AccessibilityManager.class);
        for(android.accessibilityservice.AccessibilityServiceInfo service:manager.getEnabledAccessibilityServiceList(android.accessibilityservice.AccessibilityServiceInfo.FEEDBACK_ALL_MASK)){
            android.content.pm.ServiceInfo info=service.getResolveInfo().serviceInfo;
            if(getPackageName().equals(info.packageName)&&RemoteInput.class.getName().equals(info.name))return true;
        }
        return false;
    }
    void beginPairingSetup(){
        if(isFinishing()||isDestroyed())return;
        pairingSetup=true;setupStep=0;
        new AlertDialog.Builder(this).setTitle("Finish pairing — permissions")
            .setMessage("Set up the features you want now. Android will ask for SMS, contacts, notifications, accessibility and screen capture separately. You may skip optional access. Screen capture lasts only for the approved session; you can stop sharing or revoke the laptop anytime.")
            .setPositiveButton("Continue",(d,w)->advanceSetup())
            .setNegativeButton("Not now",(d,w)->cancelSetup())
            .setOnCancelListener(d->cancelSetup()).show();
    }
    void cancelSetup(){pairingSetup=false;setupStep=0;updatePermissions();text.setText("Setup paused. Use Complete pairing & permissions to resume.");}
    void finishSetup(String message){
        pairingSetup=false;setupStep=0;updatePermissions();
        text.setText(message);
    }
    void advanceSetup(){
        if(!pairingSetup||isFinishing()||isDestroyed())return;
        updatePermissions();
        switch(setupStep++){
            case 0:{
                java.util.ArrayList<String> missing=new java.util.ArrayList<>();
                if(Build.VERSION.SDK_INT>=33&&checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS)!=PackageManager.PERMISSION_GRANTED)missing.add(Manifest.permission.POST_NOTIFICATIONS);
                if(checkSelfPermission(Manifest.permission.READ_CONTACTS)!=PackageManager.PERMISSION_GRANTED)missing.add(Manifest.permission.READ_CONTACTS);
                if(checkSelfPermission(Manifest.permission.SEND_SMS)!=PackageManager.PERMISSION_GRANTED)missing.add(Manifest.permission.SEND_SMS);
                if(missing.isEmpty()){advanceSetup();return;}
                requestPermissions(missing.toArray(new String[0]),SETUP_RUNTIME);return;
            }
            case 1:
                if(notificationAccess()){advanceSetup();return;}
                new AlertDialog.Builder(this).setTitle("Notification access")
                    .setMessage("Allow NOVA to show active notification app names and times on your paired laptop. Android opens its own settings. Enable NOVA and return here, or skip.")
                    .setPositiveButton("Open settings",(d,w)->openSetupSettings(android.provider.Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS,SETUP_NOTIFICATIONS))
                    .setNegativeButton("Skip",(d,w)->advanceSetup()).setOnCancelListener(d->cancelSetup()).show();return;
            case 2:
                if(accessibilityEnabled()){advanceSetup();return;}
                new AlertDialog.Builder(this).setTitle("Mouse and keyboard controls")
                    .setMessage("Enable NOVA session controls in Android Accessibility settings if you want laptop taps, swipes and text entry during an approved screen session. Return here afterward, or skip.")
                    .setPositiveButton("Open settings",(d,w)->openSetupSettings(android.provider.Settings.ACTION_ACCESSIBILITY_SETTINGS,SETUP_ACCESSIBILITY))
                    .setNegativeButton("Skip",(d,w)->advanceSetup()).setOnCancelListener(d->cancelSetup()).show();return;
            case 3:
                if(!notificationsAllowed(this)){finishSetup("Sharing notifications are required. Enable them in Android app settings, then resume setup.");return;}
                startSharing();return;
            case 4:
                if(ScreenService.active()){finishSetup("Pairing setup complete. Screen session active. Open REMOTE PHONE on your laptop.");return;}
                startCapture();return;
            default:finishSetup("Pairing setup complete. Open REMOTE PHONE on your laptop.");
        }
    }
    void openSetupSettings(String action,int request){
        try{startActivityForResult(new Intent(action),request);}
        catch(RuntimeException e){text.setText("Settings unavailable; you can enable this permission manually.");advanceSetup();}
    }
    void setupPermissions(){
        if(code(this).isEmpty()){text.setText("Pair your laptop first.");return;}
        job(()->{
            if(!session(this).optBoolean("approved"))return "Approve the matching laptop before setup.";
            runOnUiThread(()->{
                if(isFinishing()||isDestroyed())return;
                beginPairingSetup();
            });
            return "Approved laptop found. Complete the guided pairing setup.";
        });
    }
    void startCapture(){
        localCapturePending=false;
        if(!sharingEnabled(this)){text.setText("Start sharing first, then select screen viewing.");return;}
        if(!notificationsAllowed(this)){text.setText("Enable sharing notifications first.");return;}
        if(ScreenService.active()){text.setText("Screen sharing is already active. Open Live preview on NOVA.");return;}
        if(capturePending)return;
        new AlertDialog.Builder(this).setTitle("Start screen session")
            .setMessage("Your approved laptop can view the screen until you stop sharing or Android ends the session. Protected screens remain hidden. Choose whether to permit mouse and keyboard controls for this session.")
            .setNegativeButton(pairingSetup?"Skip screen sharing":"Cancel",(d,w)->{if(pairingSetup)finishSetup("Pairing complete without screen sharing. Other permitted features are ready.");})
            .setNeutralButton("View only",(d,w)->launchCapture(false))
            .setPositiveButton("View and control",(d,w)->launchCapture(accessibilityEnabled()))
            .setOnCancelListener(d->{if(pairingSetup)cancelSetup();}).show();
    }
    void launchCapture(boolean control){
        if(capturePending)return;
        setupCaptureControls=control;
        try{
            android.media.projection.MediaProjectionManager manager=getSystemService(android.media.projection.MediaProjectionManager.class);
            capturePending=true;
            // Request whole-display consent for interactive controls. If unsupported, view only.
            Intent request;
            try{request=control&&Build.VERSION.SDK_INT>=34?manager.createScreenCaptureIntent(android.media.projection.MediaProjectionConfig.createConfigForDefaultDisplay()):manager.createScreenCaptureIntent();}
            catch(RuntimeException unsupported){setupCaptureControls=false;request=manager.createScreenCaptureIntent();}
            startActivityForResult(request,7);
        }catch(RuntimeException e){capturePending=false;text.setText("Screen permission could not open: "+e.getClass().getSimpleName());}
    }
    void startSharing(){
        if(ScreenService.localActive()){text.setText("Stop local screen sharing before starting internet sharing.");return;}
        if(Build.VERSION.SDK_INT>=33&&checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS)!=PackageManager.PERMISSION_GRANTED){
            requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS},2);return;
        }
        if(!notificationsAllowed(this)){text.setText("Enable NOVA notifications before sharing.");return;}
        if(code(this).isEmpty()){text.setText("Pair first.");return;}
        job(()->{
            if(!session(this).optBoolean("approved")){runOnUiThread(()->{if(pairingSetup)cancelSetup();});return "Approve your laptop first.";}
            runOnUiThread(()->{
                if(isFinishing()||isDestroyed())return;
                setSharing(this,true);
                try{
                    startForegroundService(new Intent(this,LinkService.class));
                    getSystemService(NotificationManager.class).cancel(18);
                    if(pairingSetup)ui.postDelayed(()->{if(pairingSetup)advanceSetup();},800);
                }catch(RuntimeException e){if(pairingSetup)cancelSetup();text.setText("Cannot start sharing. Open NOVA and try again.");resumeNotice(this);}
            });
            return "Approved connection. Sharing enabled; check the visible notification.";
        });
    }
    @Override public void onRequestPermissionsResult(int requestCode,String[] permissions,int[] results){
        super.onRequestPermissionsResult(requestCode,permissions,results);
        if(requestCode==2&&results.length>0&&results[0]==PackageManager.PERMISSION_GRANTED)startSharing();
        updatePermissions();
        if(requestCode==SETUP_RUNTIME&&pairingSetup)ui.post(()->advanceSetup());
    }
    @Override protected void onActivityResult(int request,int result,Intent data){
        super.onActivityResult(request,result,data);
        if(request==SETUP_NOTIFICATIONS||request==SETUP_ACCESSIBILITY){if(pairingSetup)ui.post(()->advanceSetup());return;}
        if(request!=7)return;
        capturePending=false;
        boolean local=localCapturePending;localCapturePending=false;
        if(result!=RESULT_OK||data==null||(!local&&!sharingEnabled(this))){if(pairingSetup)finishSetup("Pairing complete; screen sharing not approved. Other permitted features remain available.");else text.setText("Screen sharing was not approved.");return;}
        try{
            startForegroundService(new Intent(this,ScreenService.class).putExtra("capture",data).putExtra("result",result).putExtra("controls",setupCaptureControls).putExtra("local",local));
            text.setText("Screen permission approved. Check the screen-sharing notification, then open Live preview on your laptop.");
            ui.postDelayed(()->{updatePermissions();if(pairingSetup)finishSetup(ScreenService.active()?"Pairing setup complete. Open REMOTE PHONE on your laptop.":"Pairing complete. Screen capture did not become active; check Android permissions.");},1500);
        }catch(RuntimeException e){if(pairingSetup)cancelSetup();text.setText("Could not start screen sharing: "+e.getClass().getSimpleName());}
        setupCaptureControls=false;
    }
    void localSetup(){
        if(capturePending||busy)return;
        if(ScreenService.localActive()){text.setText("Local sharing already running. "+ScreenService.current.localStatus);return;}
        if(!notificationsAllowed(this)){
            if(Build.VERSION.SDK_INT>=33&&checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS)!=PackageManager.PERMISSION_GRANTED)
                requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS},55);
            text.setText("Enable NOVA notifications, then tap local setup again.");return;
        }
        try{
            String[] addresses=LocalMirror.addresses();
            if(addresses.length==0){text.setText("Turn on phone hotspot or join a local Wi-Fi network first.");return;}
            new AlertDialog.Builder(this).setTitle("Choose your hotspot / Wi-Fi IP")
                .setItems(addresses,(d,index)->new AlertDialog.Builder(this).setTitle("Start private local mirroring?")
                    .setMessage("Internet sharing and pending cloud SMS schedules will stop. The local laptop can view and, if approved, control the active screen session. Keep the pairing ticket private. Android will ask for screen capture consent.")
                    .setNegativeButton("Cancel",null).setPositiveButton("Continue",(dialog,w)->job(()->{
                        String ticket=LocalMirror.ticket(this,addresses[index]);localTicket=ticket;
                        runOnUiThread(()->{
                            if(isFinishing()||isDestroyed())return;
                            pairingSetup=false;stopSharing(this);
                            new AlertDialog.Builder(this).setTitle("Local pairing ticket")
                                .setMessage(ticket+"\n\nCopy this privately to your laptop. Enable NOVA accessibility first if you want interactive controls.")
                                .setNeutralButton("Copy ticket",(x,y)->{copyLocalTicket();localCapturePending=true;launchCapture(accessibilityEnabled());})
                                .setPositiveButton("Start screen",(x,y)->{localCapturePending=true;launchCapture(accessibilityEnabled());})
                                .setNegativeButton("Cancel",null).show();
                        });
                        return "Local pairing prepared. Choose Start screen or Copy ticket.";
                    })).show()).show();
        }catch(Exception e){text.setText("Local setup failed: "+e.getClass().getSimpleName());}
    }
    void resumeLocal(){
        if(capturePending||busy)return;
        if(ScreenService.localActive()){text.setText(ScreenService.current.localStatus);return;}
        String address=prefs(this).getString(LocalMirror.ADDRESS,"");
        if(address.isEmpty()||!prefs(this).getString(LocalMirror.SECRET,"").matches("[a-f0-9]{32}")){localSetup();return;}
        if(!notificationsAllowed(this)){text.setText("Enable NOVA notifications before resuming.");return;}
        job(()->{
            localTicket=LocalMirror.ticket(this,address);
            runOnUiThread(()->{
                if(isFinishing()||isDestroyed())return;
                new AlertDialog.Builder(this).setTitle("Resume saved local session?")
                    .setMessage("Reuse your saved private pairing. Android will ask for screen capture approval. Internet sharing will stop.")
                    .setNegativeButton("Cancel",null).setPositiveButton("Resume",(d,w)->{
                        pairingSetup=false;stopSharing(this);localCapturePending=true;launchCapture(accessibilityEnabled());
                    }).show();
            });
            return "Saved local pairing ready.";
        });
    }
    void copyLocalTicket(){
        if(localTicket.isEmpty()){text.setText("Use Start LOCAL hotspot mirroring or Resume saved local session first.");return;}
        ((android.content.ClipboardManager)getSystemService(CLIPBOARD_SERVICE)).setPrimaryClip(ClipData.newPlainText("NOVA local ticket",localTicket));
        Toast.makeText(this,"Copied privately",Toast.LENGTH_SHORT).show();
    }
    @Override public void onCreate(Bundle saved){super.onCreate(saved);LinearLayout root=new LinearLayout(this);root.setOrientation(LinearLayout.VERTICAL);root.setPadding(24,24,24,24);ScrollView scroll=new ScrollView(this);scroll.addView(root);setContentView(scroll);
        TextView title=new TextView(this);title.setText("NOVA Remote Companion");title.setTextSize(24);root.addView(title);
        TextView details=new TextView(this);details.setText("Pair your own laptop. With your approval, share model and battery status while the visible service runs. Stop sharing or revoke anytime.");root.addView(details);
        text=new TextView(this);text.setTextIsSelectable(true);text.setText(code(this).isEmpty()?"Create a new invitation.":"Saved pairing found. Check pairing to reconnect.");root.addView(text);
        button(root,"Create invitation",v->job(()->{if(!code(this).isEmpty())throw new IOException("Revoke previous invitation first.");auth(this);String key=token();JSONObject data=new JSONObject().put("owner",uid).put("expires",System.currentTimeMillis()+300000);db(this,key,"","PUT",data.toString());prefs(this).edit().putString("code",key).commit();return "Copy invitation privately to your laptop:\n"+key+"\nExpires in 5 minutes. Tap Check pairing after requesting."; }));
        button(root,"Copy invitation",v->{String key=code(this);if(!key.isEmpty()){((android.content.ClipboardManager)getSystemService(CLIPBOARD_SERVICE)).setPrimaryClip(ClipData.newPlainText("NOVA invitation",key));Toast.makeText(this,"Copied. Share privately.",Toast.LENGTH_SHORT).show();}});
        button(root,"Check pairing",v->job(()->{pendingPeer="";JSONObject j=session(this);if(j.optBoolean("approved"))return "Approved pairing. Tap Start sharing to connect.";if(j.optLong("expires")<System.currentTimeMillis())return "Expired. Revoke and create a new invitation.";pendingPeer=j.optString("peer");return pendingPeer.isEmpty()?"Waiting for laptop request.":"Compare this laptop identity before approval:\n"+pendingPeer;}));
        approve=button(root,"Approve matching laptop",v->{final String peer=pendingPeer;if(peer.isEmpty())return;new AlertDialog.Builder(this).setTitle("Authorize your laptop?").setMessage("Approve only if this matches your laptop identity:\n"+peer+"\nShare battery and model while the service is running.").setNegativeButton("Cancel",null).setPositiveButton("Approve",(d,w)->job(()->{JSONObject j=session(this);if(!peer.equals(j.optString("peer")))throw new IOException("Request changed");db(this,code(this),"/approved","PUT","true");pendingPeer="";runOnUiThread(()->beginPairingSetup());return "Approved. Finish the guided permission setup now."; })).show();});approve.setEnabled(false);
        button(root,"Start sharing / auto reconnect",v->startSharing());
        permissionsView=new TextView(this);root.addView(permissionsView);updatePermissions();
        button(root,"Complete pairing & permissions",v->setupPermissions());
        button(root,"Grant missing SMS / contacts / notification permissions",v->requestMissingPermissions());
        button(root,"Enable notification access (app names only)",v->startActivity(new Intent(android.provider.Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS)));
        button(root,"Enable accessibility for screen controls",v->startActivity(new Intent(android.provider.Settings.ACTION_ACCESSIBILITY_SETTINGS)));
        button(root,"Start LOCAL hotspot mirroring",v->localSetup());
        button(root,"Resume saved local session",v->resumeLocal());
        button(root,"Check local connection status",v->{ScreenService screen=ScreenService.current;text.setText(screen!=null&&screen.localMode?screen.localStatus+"\n"+ScreenService.diagnostic():"Local capture is not active. Resume saved local session.");});
        button(root,"Copy local pairing ticket",v->copyLocalTicket());
        button(root,"Revoke local pairing",v->{stopService(new Intent(this,ScreenService.class));prefs(this).edit().remove(LocalMirror.SECRET).remove(LocalMirror.ADDRESS).commit();localTicket="";text.setText("Local pairing revoked.");});
        button(root,"Start screen mirroring",v->startCapture());
        button(root,"Stop screen viewing",v->{ScreenService.controls=false;stopService(new Intent(this,ScreenService.class));});
        button(root,"Enable interactive controls for this screen session",v->{if(!ScreenService.active()){text.setText("Start a screen viewing session first.");return;}new AlertDialog.Builder(this).setMessage("Allow the approved laptop to tap, swipe and navigate during this screen session? You can stop it at any time.").setNegativeButton("Cancel",null).setPositiveButton("Allow",(d,w)->{ScreenService.controls=true;startActivity(new Intent(android.provider.Settings.ACTION_ACCESSIBILITY_SETTINGS));}).show();});
        button(root,"Stop sharing",v->{if(busy)return;pairingSetup=false;stopSharing(this);text.setText("Sharing and automatic resume disabled. Pending SMS schedules cancelled. Desktop will mark the phone offline.");});
        button(root,"Revoke pairing",v->{new AlertDialog.Builder(this).setMessage("Revoke access from the paired laptop?").setNegativeButton("Cancel",null).setPositiveButton("Revoke",(d,w)->{if(busy)return;pairingSetup=false;stopSharing(this);job(()->{String key=code(this);if(!key.isEmpty())db(this,key,"","DELETE",null);prefs(this).edit().remove("code").commit();pendingPeer="";return "Pairing revoked.";});}).show();});
        if(SCREEN_REQUEST_ACTION.equals(getIntent().getAction()))handleScreenRequest(getIntent());
        else if(sharingEnabled(this)&&!code(this).isEmpty()&&notificationsAllowed(this))startSharing();
    }
    public static class LinkService extends Service {
        ScheduledExecutorService timer;volatile boolean stopped=false;long lastHeartbeat=0;boolean lastScreen=false,lastControl=false,lastReady=false;String lastCapture="";
        Notification notification(String message){PendingIntent open=PendingIntent.getActivity(this,0,new Intent(this,MainActivity.class),PendingIntent.FLAG_IMMUTABLE);PendingIntent stop=PendingIntent.getService(this,1,new Intent(this,LinkService.class).setAction("STOP"),PendingIntent.FLAG_IMMUTABLE);return new Notification.Builder(this,CHANNEL).setSmallIcon(android.R.drawable.stat_notify_sync).setContentTitle("NOVA device sharing").setContentText(message).setContentIntent(open).addAction(android.R.drawable.ic_menu_close_clear_cancel,"Stop",stop).setOnlyAlertOnce(true).setOngoing(true).build();}
        @Override public void onTaskRemoved(Intent rootIntent){super.onTaskRemoved(rootIntent);/* Foreground sharing continues unless Android or the owner stops it. */}
        @Override public int onStartCommand(Intent i,int flags,int startId){if(i!=null&&"STOP".equals(i.getAction())){setSharing(this,false);clearScreenRequest(this);prefs(this).edit().remove("scheduled_sms").commit();stopService(new Intent(this,ScreenService.class));getSystemService(NotificationManager.class).cancel(18);stopSelf();return START_NOT_STICKY;}if(timer!=null)return START_STICKY;
            if(!sharingEnabled(this)||code(this).isEmpty()||!notificationsAllowed(this)){stopSelf();return START_NOT_STICKY;}
            NotificationManager nm=getSystemService(NotificationManager.class);nm.createNotificationChannel(new NotificationChannel(CHANNEL,"NOVA connection",NotificationManager.IMPORTANCE_LOW));startForeground(17,notification("Connecting to approved laptop"));
            timer=Executors.newSingleThreadScheduledExecutor();timer.scheduleWithFixedDelay(()->{try{if(stopped||!sharingEnabled(this)||!notificationsAllowed(this)){stopSelf();return;}JSONObject s=session(this);if(!s.optBoolean("approved")){setSharing(this,false);stopSelf();return;}if(stopped||!sharingEnabled(this))return;RemoteCommands.poll(this,s);boolean activeScreen=ScreenService.active(),activeControl=activeScreen&&ScreenService.controls&&RemoteInput.current!=null,ready=ScreenService.ready();String capture=ScreenService.diagnostic();if(System.currentTimeMillis()-lastHeartbeat<15000&&activeScreen==lastScreen&&activeControl==lastControl&&ready==lastReady&&capture.equals(lastCapture))return;BatteryManager bm=getSystemService(BatteryManager.class);int battery=bm.getIntProperty(BatteryManager.BATTERY_PROPERTY_CAPACITY);if(battery<0||battery>100)battery=-1;JSONObject d=new JSONObject().put("model",Build.MODEL.substring(0,Math.min(Build.MODEL.length(),120))).put("battery",battery).put("screen",activeScreen).put("controls",activeControl).put("frameReady",ready).put("capture",capture).put("seen",new JSONObject().put(".sv","timestamp"));db(this,code(this),"/status","PUT",d.toString());lastHeartbeat=System.currentTimeMillis();lastScreen=activeScreen;lastControl=activeControl;lastReady=ready;lastCapture=capture;if(!stopped)nm.notify(17,notification(activeScreen?"Paired laptop connected • screen session active":"Paired laptop connected • background sharing active"));}catch(Exception e){if(!stopped)nm.notify(17,notification("Offline / retrying — open app to check pairing"));}},0,2,TimeUnit.SECONDS);
            return START_STICKY;}
        @Override public void onTimeout(int startId,int fgsType){stopSelf();resumeNotice(this);}
        @Override public void onDestroy(){stopped=true;clearScreenRequest(this);if(!ScreenService.localActive())stopService(new Intent(this,ScreenService.class));if(timer!=null)timer.shutdownNow();stopForeground(STOP_FOREGROUND_REMOVE);super.onDestroy();}
        @Override public IBinder onBind(Intent i){return null;}
    }
}
